# Invoice Importer

A Python CLI application that digitizes invoice images using OCR, validates extracted data, detects duplicate invoices, stores accepted records in SQLite, and generates a JSON report for records that need attention.

**Practical task:** The Night Marketer — Junior Python Developer  
**Repository:** https://github.com/NavyaAgarwal02/invoice-importer  
**Python:** 3.10+ (tested with Python 3.13)  
**OCR engine:** Tesseract 5.3.4  
**Database:** SQLite

## Overview

The importer processes invoice images and classifies each scan as:

- **Valid:** Required fields are extracted, normalized, validated, and stored.
- **Duplicate:** The scan is linked to an existing invoice rather than creating a second invoice record.
- **Needs review:** Missing, uncertain, low-confidence, or conflicting values are flagged for human verification.
- **Error:** A file that cannot be processed is reported without stopping the rest of the batch.

For the four supplied sample images, the first run produces **2 valid invoices, 1 duplicate scan, and 1 scan requiring review**. The resulting database contains **2 invoices and 4 source scans**. Running the importer again on the same directory inserts no additional records; the scans are reported as `unchanged`.

## Features

- OCR extraction using Tesseract through `pytesseract`.
- Extraction of vendor, invoice number, date, currency, subtotal, tax, and total.
- Field normalization and validation using exact decimal arithmetic.
- Configurable OCR confidence threshold.
- Duplicate detection using `(vendor_key, invoice_number)`.
- SQLite persistence with database-level integrity constraints.
- Traceability for original, duplicate, and review scans.
- JSON reporting with machine-readable reason codes and readable explanations.
- Per-file error handling so one failed image does not stop batch processing.
- Idempotent reruns that avoid inserting the same scan again.

## Requirements

- Python 3.10 or newer.
- Tesseract OCR installed on the system.
- Dependencies listed in `requirements.txt`.

SQLite is included with Python; a separate database server is not required.

## Setup

### 1. Install Tesseract OCR

Install the Tesseract application itself. Installing the Python package alone is not sufficient.

**Ubuntu / Debian**
```bash
sudo apt install tesseract-ocr
```

**macOS**
```bash
brew install tesseract
```

**Windows**

Install the UB Mannheim build from the [Tesseract for Windows page](https://github.com/UB-Mannheim/tesseract/wiki). Add the Tesseract installation directory to `PATH`, or provide its executable path with `--tesseract-cmd`.

Verify the installation:

```bash
tesseract --version
```

### 2. Create a virtual environment

```bash
python -m venv .venv
```

Activate it:

```bash
# Linux / macOS
source .venv/bin/activate

# Windows PowerShell
.venv\Scripts\Activate.ps1
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

The project uses `pytesseract`, `Pillow`, and `pytest` for testing.

## Run

The supplied invoice images are in `sample_invoices/`.

```bash
python -m invoice_import sample_invoices --db invoices.db --report output/report.json
```

### Command-line options

| Option | Description |
|---|---|
| `--db` | SQLite database file. Created if it does not exist. Default: `invoices.db`. |
| `--report` | Destination for the JSON report. Default: `output/report.json`. |
| `--min-confidence` | Minimum OCR word confidence (0–100). Fields below this threshold are flagged. Default: `70`. |
| `--tesseract-cmd` | Path to the Tesseract executable if it is not available on `PATH`. |

### Exit codes

- `0`: The run completed. `needs_review` records are normal processing outcomes.
- `1`: At least one file failed during processing.
- `2`: The application could not start, for example because the input directory or Tesseract is unavailable.

Run the same command again to check idempotency. Files already processed with the same name and content are reported as `unchanged`.

## Processing workflow

1. Discover supported image files: PNG, JPG, TIFF, BMP, and WebP.
2. Run Tesseract OCR and retain raw text and per-word confidence scores.
3. Extract the expected `Label: value` fields: invoice number, vendor, date, currency, subtotal, tax, and total.
4. Normalize values and validate required fields, formats, confidence, and arithmetic consistency.
5. Collect validation issues so a reviewer can see all reasons a scan needs attention.
6. Store invoice and source-scan information in SQLite, using a transaction per file.
7. Write a JSON report with each file's processing result and review reasons.

Each file is processed independently. A corrupt or unprocessable image is reported as an error while the remaining files continue. Failed files are not stored as completed scans, so a later run can retry them.

## Validation and manual review

A scan is marked `needs_review` and is not inserted as a new invoice when, for example:

- A required field is missing or contains a placeholder such as `[not supplied]`.
- A value cannot be parsed reliably, such as a damaged amount or unrecognized date.
- A field appears more than once with conflicting values.
- OCR confidence for a field is below the configured threshold.
- Subtotal plus tax does not equal the total.
- The scan conflicts with an invoice already stored under the same duplicate key.

The JSON report includes a machine-readable reason code, the affected field, and a human-readable explanation.

### Sample case: damaged total

The supplied `invoice-103-review.png` contains a damaged total. Tesseract returned `1170.00` with only **14% confidence**.

The importer flags the scan for low OCR confidence and an arithmetic mismatch: `1000.00 + 180.00` equals `1180.00`, not `1170.00`.

The report may show `1180.00` as a hint for the reviewer, but the importer **does not apply that value automatically**. The scan remains in `needs_review` until a person verifies it. This avoids silently converting uncertain OCR output into financial data.

## Database design and duplicate detection

The schema is defined in `migrations/001_init.sql` and applied automatically when the application starts. The applied migration version is tracked with `PRAGMA user_version`.

- **`invoices`:** One row per accepted invoice. Monetary amounts are stored as integer paise rather than floating-point values. A database `CHECK` constraint enforces `subtotal + tax = total`.
- **`source_scans`:** One row per processed scan, including duplicates and records requiring review. It stores the filename, SHA-256 file hash, raw OCR text, status, review reasons, and a link to the invoice where applicable.
- **`v_invoice_sources`:** A view listing each invoice alongside its source scans.

### Duplicate key: `(vendor_key, invoice_number)`

The duplicate key is enforced with a `UNIQUE` constraint.

- Invoice numbers are normalized to uppercase.
- Vendor names are normalized by collapsing whitespace, applying case-folding, and removing trailing punctuation.
- This makes `Acme Office Supplies` and `ACME OFFICE SUPPLIES` match.
- Invoice number alone is insufficient because different vendors can issue invoices with the same number.
- A file hash alone is insufficient because two different images can represent the same invoice.

| Scenario | Behaviour |
|---|---|
| Same key and same invoice values | Store the scan as `duplicate` and link it to the existing invoice. Do not create another invoice. |
| Same key but conflicting date, currency, or amounts | Mark the scan `needs_review` with `DUPLICATE_KEY_CONFLICT`. Do not modify the existing invoice. |
| Same filename and file hash processed again | Report it as `unchanged`. Do not insert another scan or invoice. |

## Assumptions

- Ambiguous dates such as `01/10/2026` are interpreted day-first (`DD/MM/YYYY`), consistent with the Indian date convention. When both day and month are 12 or below and differ, the report includes a `DATE_FORMAT_ASSUMED` warning.
- Amounts support plain numbers, western grouping (for example, `1,200.50`), and Indian grouping (for example, `1,20,050.50`).
- Ambiguous comma formats such as `1,20` are rejected rather than guessed.
- Amounts may have no more than two decimal places, and currency must be a three-letter code.
- Input invoices follow the supplied sample files' `Label: value` layout, with one value per line.
- Original scans are processed before files with a `-copy` suffix, so the original scan establishes the canonical vendor display name.

## Tests

Run the test suite:

```bash
python -m pytest -q
```

The project contains **15 tests**. Most use fixed OCR text and do not depend on the installed Tesseract version. The real-engine test, `test_real_ocr_on_the_four_sample_images`, is skipped automatically if Tesseract is unavailable.

| Test file | Coverage |
|---|---|
| `tests/test_validation.py` | Field normalization, dates, amounts in paise, subtotal/tax/total consistency, exact decimal arithmetic, and comma handling. |
| `tests/test_duplicates.py` | Duplicate linking, idempotent reruns, conflicting amounts under the same key, and identical invoice numbers from different vendors. |
| `tests/test_review.py` | Missing or unreadable values, low OCR confidence, conflicting values, review-scan traceability, and file-level failure handling. |

## Sample output

The `sample_output/` directory contains:

- `report.json`: First-run report — 2 valid invoices, 1 duplicate, and 1 scan requiring review.
- `report_second_run.json`: Second-run report showing the files as `unchanged`.
- `run1_console.txt` and `run2_console.txt`: Console output from both runs.
- `invoices.db` and `invoices_dump.sql`: Resulting SQLite database and readable SQL dump.

The sample database contains **2 invoices and 4 source scans**.

## Project structure

```text
invoice_import/   CLI, OCR, parsing, validation, database, pipeline, reporting, and models
migrations/       001_init.sql
tests/            Validation, duplicate, review, and test configuration files
sample_invoices/  Four supplied invoice images
sample_output/    JSON reports, console logs, database, and SQL dump
```

## Limitations and possible improvements

**Current limitations**

- The parser supports the sample `Label: value` layout. Invoices with tables, line items, or multi-column layouts require a more capable parser.
- OCR uses a single Tesseract configuration (`--psm 6`) and does not currently apply image preprocessing such as deskewing, denoising, or upscaling.
- Confidence matching is based on word text. If a word appears more than once, the lower confidence is used. This is conservative but not position-specific.
- The current data model supports one currency per invoice and does not store line items.
- There is no user management, password protection, or dedicated concurrent-writer coordination beyond SQLite's locking.
- CSV export is not implemented; the report is JSON.

**Potential next steps**

- **Human correction:** Add a `corrections` table containing the scan ID, field, corrected value, reviewer, and timestamp. Revalidate corrected values before importing them while preserving the original OCR text for auditability. A CLI workflow would be a practical first step.
- **OCR retries:** Add bounded retries around OCR processing. For low-confidence scans, retry with image preprocessing and an alternative page segmentation mode before sending the scan for review.
- **Additional formats:** Add CSV export and broader invoice-layout support if required.

## AI assistance, time spent, and unfinished work

**AI assistance:** Claude (Anthropic) was used to assist with drafting the implementation, tests, and this README. I will be prepared to explain the design decisions and make a small change during a follow-up walkthrough. The implementation should be reviewed and understood before the walkthrough.

**Time spent:** Approximately 2 hours **only if this reflects the actual time spent**. Update this statement if your actual duration was different.

**Unfinished work:** A human-correction command, image preprocessing and OCR retries, CSV export, and support for table-based or line-item invoice layouts have not been implemented. These are documented as limitations and potential next steps above.
