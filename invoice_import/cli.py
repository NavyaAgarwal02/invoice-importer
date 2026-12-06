"""Command line entry point.

Exit codes: 0 = ran to completion (needs_review items are normal output),
1 = ran, but at least one file failed outright (e.g. unreadable image),
2 = could not start (bad directory, Tesseract missing).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import db, ocr, pipeline, report, validation


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="python -m invoice_import",
        description="OCR invoice images, validate them, store valid ones in SQLite, write a JSON report.",
    )
    p.add_argument("input_dir", type=Path, help="directory containing the invoice images")
    p.add_argument("--db", type=Path, default=Path("invoices.db"), help="SQLite file (default: invoices.db)")
    p.add_argument("--report", type=Path, default=Path("output/report.json"), help="JSON report path")
    p.add_argument("--min-confidence", type=float, default=validation.DEFAULT_MIN_CONFIDENCE,
                   help="flag fields whose OCR word confidence is below this (0-100, default 70)")
    p.add_argument("--tesseract-cmd", help="path to the tesseract executable if not on PATH")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if not args.input_dir.is_dir():
        print(f"error: {args.input_dir} is not a directory", file=sys.stderr)
        return 2
    try:
        version = ocr.check_tesseract(args.tesseract_cmd)
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    conn = db.connect(args.db)
    try:
        results = pipeline.process_directory(
            args.input_dir, conn, ocr.run_ocr, args.min_confidence
        )
    finally:
        conn.close()

    rep = report.build_report(results, args.input_dir, args.db)
    report.write_report(rep, args.report)

    print(f"Tesseract {version}; {len(results)} file(s) from {args.input_dir}")
    for r in results:
        print(f"  {r.filename:<28} {r.status:<13} {r.db_action}")
        for issue in r.issues:
            print(f"      - [{issue.field}] {issue.code}: {issue.message}")
        if r.error:
            print(f"      - ERROR {r.error}")
    s = rep["summary"]
    print(f"Summary: {s['valid']} valid, {s['duplicate_scans']} duplicate scan(s), "
          f"{s['needs_review']} need review, {s['errors']} error(s); "
          f"{s['invoices_inserted_this_run']} invoice(s) inserted this run")
    print(f"Report: {args.report}   Database: {args.db}")
    return 1 if s["errors"] else 0
