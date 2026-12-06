"""SQLite storage: migrations and idempotent import of one scan."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from .models import InvoiceRecord, Issue, ScanResult

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"


def connect(db_path: str | Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    migrate(conn)
    return conn


def migrate(conn: sqlite3.Connection) -> None:
    """Apply migrations/NNN_*.sql files newer than PRAGMA user_version."""
    current = conn.execute("PRAGMA user_version").fetchone()[0]
    for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
        version = int(path.name.split("_", 1)[0])
        if version > current:
            conn.executescript(path.read_text(encoding="utf-8"))
            conn.execute(f"PRAGMA user_version = {version}")
            conn.commit()
            current = version


def store_scan(conn: sqlite3.Connection, result: ScanResult) -> None:
    """Persist one scan result and set result.status / db_action / invoice_id.

    Everything for one file happens in a single transaction. Running the same
    directory again never inserts a second invoice: the file is recognised by
    (filename, sha256), and a different file with the same vendor + invoice
    number is linked to the existing invoice as a duplicate scan.
    """
    with conn:
        existing = conn.execute(
            "SELECT status, invoice_id FROM source_scans WHERE filename = ? AND sha256 = ?",
            (result.filename, result.sha256),
        ).fetchone()

        # A scan already linked to an invoice is never changed again.
        if existing is not None and existing["invoice_id"] is not None:
            result.status = existing["status"]
            result.invoice_id = existing["invoice_id"]
            result.db_action = "unchanged"
            return

        record = result.record
        if record is not None:
            invoice = conn.execute(
                "SELECT * FROM invoices WHERE vendor_key = ? AND invoice_number = ?",
                (record.vendor_key, record.invoice_number),
            ).fetchone()
            if invoice is None:
                cur = conn.execute(
                    """INSERT INTO invoices (invoice_number, vendor, vendor_key, invoice_date,
                           currency, subtotal_paise, tax_paise, total_paise)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        record.invoice_number, record.vendor, record.vendor_key,
                        record.invoice_date.isoformat(), record.currency,
                        record.subtotal_paise, record.tax_paise, record.total_paise,
                    ),
                )
                result.invoice_id = cur.lastrowid
                result.status, result.db_action = "valid", "inserted"
            else:
                differing = _differing_fields(invoice, record)
                if differing:
                    first = conn.execute(
                        "SELECT filename FROM source_scans WHERE invoice_id = ? ORDER BY id LIMIT 1",
                        (invoice["id"],),
                    ).fetchone()
                    result.issues.append(
                        Issue(
                            "invoice_number",
                            "DUPLICATE_KEY_CONFLICT",
                            f"same vendor + invoice number as invoice #{invoice['id']} "
                            f"(first scan: {first['filename'] if first else 'unknown'}) "
                            f"but {', '.join(differing)} differ",
                        )
                    )
                    result.record = None  # not imported
                else:
                    result.invoice_id = invoice["id"]
                    result.status, result.db_action = "duplicate", "linked_duplicate"

        if result.record is None:
            result.status = "needs_review"
            result.invoice_id = None
            result.db_action = "unchanged" if existing is not None else "stored_for_review"

        conn.execute(
            """INSERT INTO source_scans (filename, sha256, raw_ocr_text, status, invoice_id,
                                         issues_json, warnings_json)
               VALUES (?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT (filename, sha256) DO UPDATE SET
                   raw_ocr_text = excluded.raw_ocr_text, status = excluded.status,
                   invoice_id = excluded.invoice_id, issues_json = excluded.issues_json,
                   warnings_json = excluded.warnings_json""",
            (
                result.filename, result.sha256, result.raw_ocr_text, result.status,
                result.invoice_id,
                json.dumps([i.to_dict() for i in result.issues]),
                json.dumps([w.to_dict() for w in result.warnings]),
            ),
        )


def _differing_fields(row: sqlite3.Row, record: InvoiceRecord) -> list[str]:
    pairs = {
        "invoice_date": (row["invoice_date"], record.invoice_date.isoformat()),
        "currency": (row["currency"], record.currency),
        "subtotal": (row["subtotal_paise"], record.subtotal_paise),
        "tax": (row["tax_paise"], record.tax_paise),
        "total": (row["total_paise"], record.total_paise),
    }
    return [name for name, (old, new) in pairs.items() if old != new]
