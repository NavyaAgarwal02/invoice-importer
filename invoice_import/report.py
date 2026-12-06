"""Build and write the JSON review report."""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from . import parsing
from .models import ScanResult


def _record_dict(r: ScanResult) -> dict | None:
    rec = r.record
    if rec is None:
        return None
    return {
        "invoice_number": rec.invoice_number,
        "vendor": rec.vendor,
        "invoice_date": rec.invoice_date.isoformat(),
        "currency": rec.currency,
        "subtotal": parsing.paise_to_str(rec.subtotal_paise),
        "tax": parsing.paise_to_str(rec.tax_paise),
        "total": parsing.paise_to_str(rec.total_paise),
        "subtotal_paise": rec.subtotal_paise,
        "tax_paise": rec.tax_paise,
        "total_paise": rec.total_paise,
    }


def build_report(results: list[ScanResult], input_dir: Path, db_path: Path) -> dict:
    counts = Counter(r.status for r in results)
    files = []
    for r in results:
        files.append(
            {
                "source_filename": r.filename,
                "sha256": r.sha256,
                "status": r.status,
                "db_action": r.db_action,
                "invoice_id": r.invoice_id,
                "raw_ocr_text": r.raw_ocr_text,
                "extracted_raw": r.extracted,
                "normalized_record": _record_dict(r),
                "validation": {
                    "passed": r.status in ("valid", "duplicate"),
                    "reasons": [i.to_dict() for i in r.issues],
                    "warnings": [w.to_dict() for w in r.warnings],
                },
                "error": r.error,
            }
        )
    return {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "input_dir": str(input_dir),
        "database": str(db_path),
        "summary": {
            "files_processed": len(results),
            "valid": counts["valid"],
            "duplicate_scans": counts["duplicate"],
            "invoices_inserted_this_run": sum(r.db_action == "inserted" for r in results),
            "needs_review": counts["needs_review"],
            "errors": counts["error"],
        },
        "needs_review": [
            {
                "source_filename": r.filename,
                "reasons": [i.to_dict() for i in r.issues],
            }
            for r in results
            if r.status == "needs_review"
        ],
        "errors": [
            {"source_filename": r.filename, "error": r.error}
            for r in results
            if r.status == "error"
        ],
        "files": files,
    }


def write_report(report: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
