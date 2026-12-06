"""Incomplete / ambiguous input must go to needs_review with a reason, and a
failing file must not stop the others."""

import json
import shutil
from pathlib import Path

import pytest

from invoice_import import ocr, parsing, pipeline, report, validation
from invoice_import.models import OcrResult

from conftest import REVIEW_103, VALID_102

SAMPLES = Path(__file__).resolve().parent.parent / "sample_invoices"


def test_missing_date_and_unreadable_total_need_review():
    record, issues, _ = validation.validate(parsing.extract_fields(REVIEW_103))

    assert record is None
    by_field = {i.field: i for i in issues}
    assert by_field["invoice_date"].code == "MISSING_FIELD"
    assert by_field["total"].code == "UNREADABLE_VALUE"
    # Reviewer gets the arithmetic as a hint, but it is not applied.
    assert "1180.00" in by_field["total"].message and "not applied" in by_field["total"].message


def test_low_confidence_total_is_flagged_even_when_it_parses():
    # What real Tesseract did with "11?0.00": it read "1170.00" at 14% confidence.
    text = REVIEW_103.replace("11?0.00", "1170.00").replace("[not supplied]", "2026-10-03")
    words = [("1170.00", 14.0), ("1000.00", 95.0), ("180.00", 96.0)]

    record, issues, _ = validation.validate(parsing.extract_fields(text), words)

    assert record is None
    assert {i.code for i in issues} == {"LOW_OCR_CONFIDENCE", "TOTAL_MISMATCH"}


def test_conflicting_values_for_one_field_are_ambiguous():
    text = VALID_102 + "Total: 1780.00\n"
    record, issues, _ = validation.validate(parsing.extract_fields(text))

    assert record is None
    assert [(i.field, i.code) for i in issues] == [("total", "AMBIGUOUS_FIELD")]


def test_review_scan_is_stored_for_traceability_but_not_as_invoice(conn, make_dir):
    input_dir, ocr_fn = make_dir({"invoice-103-review.png": REVIEW_103})
    [result] = pipeline.process_directory(input_dir, conn, ocr_fn)

    assert result.status == "needs_review" and result.invoice_id is None
    assert conn.execute("SELECT COUNT(*) FROM invoices").fetchone()[0] == 0
    row = conn.execute("SELECT status, raw_ocr_text, issues_json FROM source_scans").fetchone()
    assert row["status"] == "needs_review"
    assert "11?0.00" in row["raw_ocr_text"]  # raw text is kept untouched
    assert {i["field"] for i in json.loads(row["issues_json"])} == {"invoice_date", "total"}


def test_one_failing_file_does_not_stop_the_rest(conn, make_dir, tmp_path):
    input_dir, ocr_fn = make_dir(
        {"a.png": VALID_102, "b-broken.png": OSError("cannot identify image file"), "c.png": REVIEW_103}
    )
    results = pipeline.process_directory(input_dir, conn, ocr_fn)

    assert [r.status for r in results] == ["valid", "error", "needs_review"]
    assert "cannot identify image file" in results[1].error

    rep = report.build_report(results, input_dir, tmp_path / "x.db")
    assert rep["summary"]["errors"] == 1
    assert rep["errors"][0]["source_filename"] == "b-broken.png"
    assert len(rep["files"]) == 3


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="Tesseract not installed")
def test_real_ocr_on_the_four_sample_images(conn):
    """End-to-end with the real OCR engine. Skipped if Tesseract is missing."""
    results = pipeline.process_directory(SAMPLES, conn, ocr.run_ocr)
    status = {r.filename: r.status for r in results}

    assert status == {
        "invoice-101.png": "valid",
        "invoice-101-copy.png": "duplicate",
        "invoice-102.png": "valid",
        "invoice-103-review.png": "needs_review",
    }
    assert conn.execute("SELECT COUNT(*) FROM invoices").fetchone()[0] == 2
