# Invoice importer

A small Python CLI for The Night Marketer practical task. It runs OCR on invoice images, extracts and validates the fields, stores valid invoices in SQLite, and writes a JSON review report.

Tested with Python 3.13 and Tesseract 5.3.4.

## Setup

**1. Install Tesseract OCR** (the program itself, not just the Python package)

- Ubuntu / Debian: `sudo apt install tesseract-ocr`
- macOS: `brew install tesseract`
- Windows: install the UB Mannheim build from https://github.com/UB-Mannheim/tesseract/wiki, then either add its folder to PATH or pass `--tesseract-cmd "C:\Program Files\Tesseract-OCR\tesseract.exe"` when running.

Check it works: `tesseract --version`

**2. Install the Python dependencies** (Python 3.10 or newer)

```
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Dependencies: `pytesseract`, `Pillow`, and `pytest` for the tests. SQLite comes with Python, so no database server is needed.

## Run

Put the four images in one directory (they are already in `sample_invoices/`) and run:

```
python -m invoice_import sample_invoices --db invoices.db --report output/report.json
```

| Option | Meaning |
| --- | --- |
| `--db` | SQLite file, created if missing (default `invoices.db`) |
| `--report` | JSON report path (default `output/report.json`) |
| `--min-confidence` | flag any field whose OCR word confidence is below this, 0 to 100 (default 70) |
| `--tesseract-cmd` | path to the tesseract executable if it is not on PATH |

Exit code is 0 when the run completes (needs_review items are normal output), 1 if at least one file failed outright, 2 if it could not start (missing directory or Tesseract).

Run it a second time on the same directory and nothing new is inserted. Every file is reported as `unchanged`.

## Tests

```
python -m pytest -q
```

There are 15 tests. They use fixed OCR text, so they do not depend on the Tesseract version. The one exception is `test_real_ocr_on_the_four_sample_images`, which runs the real engine and is skipped automatically if Tesseract is not installed.

- `tests/test_validation.py`: valid fields are normalized (dates, amounts to paise), subtotal + tax must equal total, exact decimal math, and comma handling.
- `tests/test_duplicates.py`: a duplicate scan is linked and not inserted, running twice changes nothing, same number with different amounts goes to review, same number from another vendor is a different invoice.
- `tests/test_review.py`: missing or unreadable values, low OCR confidence, conflicting values, review scans are stored for traceability, and one failing file does not stop the others.

## What the program does

1. Finds the image files in the directory (png, jpg, tif, bmp, webp).
2. Runs Tesseract on each one and keeps the raw text and the per-word confidence scores.
3. Reads the `Label: value` lines for invoice number, vendor, date, currency, subtotal, tax and total.
4. Normalizes the values and validates them. All problems are collected, so a reviewer sees every reason at once.
5. In one transaction per file, writes to SQLite and records the scan.
6. Writes the JSON report.

Each file is wrapped in its own try/except. If one image is corrupt, it is reported as `error` and the rest still run. Errors are not stored in the database, so a later run retries them.

## Database and the duplicate key

Schema: `migrations/001_init.sql`, applied automatically on start (tracked with `PRAGMA user_version`).

- `invoices`: one row per real invoice. Amounts are integer **paise**, not floats. A `CHECK` constraint enforces `subtotal + tax = total` in the database itself.
- `source_scans`: one row per scanned file, including duplicates and scans that need review. It holds the filename, a SHA-256 of the file, the raw OCR text, the status, the reasons, and a link to the invoice.
- `v_invoice_sources`: a view listing each invoice with all of its source scans.

**Duplicate key: `(vendor_key, invoice_number)`**, enforced with a `UNIQUE` constraint.

- `invoice_number` is upper-cased. `vendor_key` is the vendor name with spaces collapsed, case-folded, and trailing punctuation removed. That makes "Acme Office Supplies" and "ACME OFFICE SUPPLIES" the same vendor, which is what the second scan of TNM-101 needs.
- I did not use invoice number alone because invoice numbers are only unique per vendor. Two different vendors can both issue "101".
- I did not use the file hash because the duplicate scan is a different image of the same invoice, so its hash is different.

How the cases behave:

- Same key and same values: the scan is stored as `duplicate`, linked to the existing invoice. No new invoice.
- Same key but different date, currency or amounts: not imported. It goes to `needs_review` with `DUPLICATE_KEY_CONFLICT`, and the stored invoice is not touched.
- Same file (same name and hash) seen again: `unchanged`. This is what makes repeated runs safe.

## What goes to needs_review

A scan goes to `needs_review` (and is never inserted into `invoices`) when any of these is true:

- A required field is missing or a placeholder such as `[not supplied]`.
- A value cannot be read with certainty (for example `11?0.00`, an unrecognised date, a bad invoice number).
- A field appears twice with different values.
- Tesseract's confidence for the field is below the threshold.
- `subtotal + tax` does not equal `total`.
- It conflicts with an already stored invoice.

The report lists the machine-readable code, the field, and a plain message for every reason.

**A real example from the sample files:** `invoice-103-review.png` has a damaged total, `11?0.00`. Tesseract did not report the `?`. It guessed `1170.00` with a confidence of only 14. If I had trusted the text alone, it would have looked like a clean number. The importer flags it twice, once for low confidence and once because 1000.00 + 180.00 is 1180.00, not 1170.00. The message mentions 1180.00 as a hint for the reviewer, but it is not applied automatically.

## Assumptions

- Dates written as `01/10/2026` are read day-first (DD/MM/YYYY), the Indian convention. That gives 2026-10-01, which matches the original scan. When the day and month are both 12 or less and differ, the import still goes ahead but a `DATE_FORMAT_ASSUMED` warning is added to the report, so the assumption is visible and not silent.
- Amounts accept plain, western (`1,200.50`) and Indian (`1,20,050.50`) grouping. A pattern like `1,20` is rejected because it could be a decimal comma.
- No more than 2 decimal places. Currency must be a 3-letter code.
- Invoices follow the `Label: value` layout of the sample files, one value per line.
- Duplicate scans are processed with originals first (a `-copy` file sorts after its original), so the first scan imported is the canonical one and supplies the vendor display name.

## Limitations

- The parser only knows the `Label: value` layout. A real invoice with tables, line items, or multi-column layouts would need a different parser.
- OCR is run with a single setting (`--psm 6`) and no image preprocessing (deskew, denoise, upscaling). Poor scans will fail more often.
- The confidence check matches words by text, so if the same word appears twice on a page it uses the lower score. This is conservative but not exact.
- Only one currency per invoice, and no line items.
- No password, API or user management, and no concurrent-writer handling beyond SQLite's own locking.
- JSON only. There is no CSV export.

## Where I would add human correction and retries

- **Human correction:** add a `corrections` table (scan id, field, corrected value, who, when). A reviewer fixes the value for a `needs_review` scan, and the importer re-runs validation on the corrected values (not on the OCR) and then inserts. The raw OCR text stays unchanged for the audit trail. This would be a small CLI command first, a UI only if needed.
- **Retries:** errors are intentionally not stored, so re-running the command retries them. For transient failures I would add a bounded retry (for example 2 attempts) around OCR in `pipeline.process_file`. For low-confidence scans I would retry once with preprocessing (upscale, threshold) and a different `--psm`, and only send it to review if it still fails.

## Sample output (`sample_output/`)

- `report.json`: report from the first run (2 valid, 1 duplicate, 1 needs review).
- `report_second_run.json`: report from a second run on the same directory (every file `unchanged`).
- `run1_console.txt`, `run2_console.txt`: terminal output of both runs.
- `invoices.db` and `invoices_dump.sql`: the resulting database and a readable SQL dump. It has 2 invoices and 4 scans.

## Project layout

```
invoice_import/   cli.py, ocr.py, parsing.py, validation.py, db.py, pipeline.py, report.py, models.py
migrations/       001_init.sql
tests/            test_validation.py, test_duplicates.py, test_review.py, conftest.py
sample_invoices/  the four supplied images
sample_output/    generated report, console logs, database
```

## AI tools, time spent, and unfinished parts

**AI use:** I used Claude (Anthropic) to help draft the code, tests and this README. [EDIT BEFORE SENDING: say what you reviewed, ran and changed yourself, so this is accurate.] I can explain the design and make a small change in a walkthrough.

**Time spent:** [FILL IN your real time. The task asks you to stop at about two hours.]

**Unfinished or not done:** no human-correction command, no image preprocessing or OCR retry, no CSV output, no support for table or line-item layouts (see Limitations and the section above).
