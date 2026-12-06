"""Duplicate scans and repeated imports."""

import json

from invoice_import import pipeline

from conftest import COPY_101, VALID_101, VALID_102


def _counts(conn):
    invoices = conn.execute("SELECT COUNT(*) FROM invoices").fetchone()[0]
    scans = conn.execute("SELECT COUNT(*) FROM source_scans").fetchone()[0]
    return invoices, scans


def test_duplicate_scan_is_linked_not_inserted(conn, make_dir):
    input_dir, ocr = make_dir(
        {"invoice-101.png": VALID_101, "invoice-101-copy.png": COPY_101, "invoice-102.png": VALID_102}
    )
    results = pipeline.process_directory(input_dir, conn, ocr)
    by_name = {r.filename: r for r in results}

    assert by_name["invoice-101.png"].status == "valid"
    assert by_name["invoice-101-copy.png"].status == "duplicate"
    assert by_name["invoice-101-copy.png"].invoice_id == by_name["invoice-101.png"].invoice_id
    assert _counts(conn) == (2, 3)  # 2 invoices, but all 3 scans are kept

    sources = conn.execute(
        "SELECT filename FROM v_invoice_sources WHERE invoice_number = 'TNM-101' ORDER BY filename"
    ).fetchall()
    assert [r["filename"] for r in sources] == ["invoice-101-copy.png", "invoice-101.png"]


def test_running_twice_does_not_insert_again(conn, make_dir):
    input_dir, ocr = make_dir(
        {"invoice-101.png": VALID_101, "invoice-101-copy.png": COPY_101, "invoice-102.png": VALID_102}
    )
    pipeline.process_directory(input_dir, conn, ocr)
    before = _counts(conn)
    ids_before = [r[0] for r in conn.execute("SELECT id FROM invoices ORDER BY id")]

    second = pipeline.process_directory(input_dir, conn, ocr)

    assert _counts(conn) == before
    assert [r[0] for r in conn.execute("SELECT id FROM invoices ORDER BY id")] == ids_before
    assert {r.db_action for r in second} == {"unchanged"}
    # the report status is the same on a rerun: copy is still a duplicate
    assert {r.filename: r.status for r in second}["invoice-101-copy.png"] == "duplicate"


def test_same_invoice_number_with_different_amounts_goes_to_review(conn, make_dir):
    changed = VALID_101.replace("1200.50", "2000.00").replace("216.09", "360.00").replace("1416.59", "2360.00")
    input_dir, ocr = make_dir({"a-invoice-101.png": VALID_101, "b-invoice-101-changed.png": changed})
    results = pipeline.process_directory(input_dir, conn, ocr)

    assert [r.status for r in results] == ["valid", "needs_review"]
    assert results[1].issues[0].code == "DUPLICATE_KEY_CONFLICT"
    assert _counts(conn) == (1, 2)
    # the stored invoice keeps the first scan's amounts; nothing was overwritten
    assert conn.execute("SELECT total_paise FROM invoices").fetchone()[0] == 141659


def test_same_invoice_number_from_another_vendor_is_a_different_invoice(conn, make_dir):
    other_vendor = VALID_101.replace("Acme Office Supplies", "Delta Traders")
    input_dir, ocr = make_dir({"x.png": VALID_101, "y.png": other_vendor})
    results = pipeline.process_directory(input_dir, conn, ocr)

    assert [r.status for r in results] == ["valid", "valid"]
    assert _counts(conn) == (2, 2)
