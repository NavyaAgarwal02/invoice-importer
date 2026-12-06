# Invoice Importer

A lightweight Python CLI application that digitizes invoice images using
OCR, validates extracted data, identifies duplicates, stores valid
invoice records in SQLite, and generates a JSON review report.

**Built for:** The Night Marketer --- Junior Python Developer Practical
Task\
**Python:** 3.10+ (tested with Python 3.13)\
**OCR engine:** Tesseract 5.3.4\
**Database:** SQLite

## Overview

The importer processes invoice images and separates records into
actionable outcomes:

-   **Valid invoices** are normalized, validated, and stored in SQLite.
-   **Duplicate scans** are linked to the existing invoice rather than
    creating another invoice record.
-   **Uncertain or conflicting records** are flagged for manual review
    instead of being silently corrected.
-   **File-level errors** are reported without stopping the processing
    of other images.

The sample run produces **2 valid invoices, 1 duplicate scan, and 1 scan
requiring review**. Running the importer again on the same input leaves
the records unchanged.

## Features

-   OCR extraction using Tesseract and `pytesseract`.
-   Field extraction for vendor, invoice number, date, currency,
    subtotal, tax, and total.
-   Field normalization and validation, including exact decimal
    arithmetic.
-   Configurable OCR confidence threshold.
-   Duplicate detection using a vendor-and-invoice-number key.
-   SQLite persistence with database-level integrity constraints.
-   Traceable source scans, including duplicate and review records.
-   JSON reporting with machine-readable review reasons.
-   Per-file error handling so one problematic image does not stop the
    batch.
-   Repeatable runs that avoid inserting the same scan again.

## Setup

### 1. Install Tesseract OCR

Install the Tesseract application. Installing the Python package alone
is not sufficient.

**Ubuntu / Debian**

``` bash
sudo apt install tesseract-ocr
```

**macOS**

``` bash
brew install tesseract
```

**Windows**

Install the UB Mannheim build from the [Tesseract for Windows
page](https://github.com/UB-Mannheim/tesseract/wiki). Add the
installation directory to `PATH`, or pass the executable path using
`--tesseract-cmd`.

Verify the installation:

``` bash
tesseract --version
```

### 2. Create a virtual environment and install dependencies

Python 3.10 or newer is required.

``` bash
python -m venv .venv
```

Activate it:

``` bash
# Linux / macOS
source .venv/bin/activate

# Windows PowerShell
.venv\Scripts\Activate.ps1
```

Install the dependencies:

``` bash
pip install -r requirements.txt
```

The project uses `pytesseract`, `Pillow`, and `pytest` for testing.
SQLite is included with Python, so a separate database server is not
required.

## Run the importer

The supplied invoice images are in `sample_invoices/`.

``` bash
python -m invoice_import sample_invoices --db invoices.db --report output/report.json
```

### Command-line options

  -----------------------------------------------------------------------
  Option                              Description
  ----------------------------------- -----------------------------------
  `--db`                              SQLite database file. Created if it
                                      does not exist. Default:
                                      `invoices.db`.

  `--report`                          Destination for the JSON report.
                                      Default: `output/report.json`.

  `--min-confidence`                  Minimum OCR word confidence, from 0
                                      to 100. Fields below this threshold
                                      are flagged. Default: `70`.

  `--tesseract-cmd`                   Path to the Tesseract executable
                                      when it is not available on `PATH`.
  -----------------------------------------------------------------------

**Exit codes**

-   `0`: The run completed. Records marked `needs_review` are normal
    processing outcomes.
-   `1`: At least one file failed during processing.
-   `2`: The application could not start, for example because the input
    directory or Tesseract is unavailable.

Run the same command again to verify idempotency. Files already
processed with the same name and content are reported as `unchanged`,
and no new invoice or scan records are inserted.

## Processing workflow

1.  Discover supported image files: PNG, JPG, TIFF, BMP, and WebP.
2.  Run Tesseract OCR and retain the raw text and per-word confidence
    scores.
3.  Extract the expected `Label: value` fields: invoice number, vendor,
    date, currency, subtotal, tax, and total.
4.  Normalize values and validate required fields, formats, confidence,
    and arithmetic consistency.
5.  Collect all validation issues so the reviewer can see every reason a
    scan needs attention.
6.  Store the invoice and source-scan information in SQLite in a
    transaction per file.
7.  Generate a JSON report containing the processing result and any
    review reasons.

Each file is processed independently. If an image is corrupt or cannot
be processed, it is reported as an error and the remaining files
continue. Failed files are not recorded as completed database scans,
allowing a later run to retry them.

## Validation and review handling

A scan is marked `needs_review` and is not inserted as a new invoice
when, for example:

-   A required field is missing or contains a placeholder such as
    `[not supplied]`.
-   A value cannot be parsed reliably, such as a damaged amount or
    unrecognised date.
-   A field appears more than once with conflicting values.
-   OCR confidence for a field is below the configured threshold.
-   Subtotal plus tax does not equal the total.
-   The scan conflicts with an invoice already stored under the same
    duplicate key.

The JSON report includes a machine-readable reason code, the affected
field, and a human-readable explanation.

### Example: damaged total in `invoice-103-review.png`

The sample contains a damaged total. Tesseract returned `1170.00` with
only **14% confidence**, although the source value is unclear.

The importer flags the scan for both low OCR confidence and an
arithmetic mismatch: `1000.00 + 180.00` equals `1180.00`, not `1170.00`.

The report may show `1180.00` as a hint for the reviewer, but the
importer **does not apply that value automatically**. The record remains
in `needs_review` until a person verifies it.

This avoids silently turning an uncertain OCR result into financial
data.

## Database design and duplicate handling

The schema is defined in `migrations/001_init.sql` and is applied
automatically when the application starts. The applied migration version
is tracked using `PRAGMA user_version`.

### Tables and view

-   **`invoices`**: One row per accepted invoice. Monetary amounts are
    stored as integer paise rather than floating-point values. A
    database `CHECK` constraint enforces `subtotal + tax = total`.
-   **`source_scans`**: One row per processed scan, including duplicates
    and records requiring review. It stores the filename, SHA-256 file
    hash, raw OCR text, status, review reasons, and a link to the
    invoice where applicable.
-   **`v_invoice_sources`**: A view that lists each invoice alongside
    its source scans.

### Duplicate key

The duplicate key is **`(vendor_key, invoice_number)`**, enforced
through a `UNIQUE` constraint.

-   Invoice numbers are normalized to uppercase.
-   Vendor names are normalized by collapsing whitespace, applying
    case-folding, and removing trailing punctuation.
-   This makes variations such as `Acme Office Supplies` and
    `ACME OFFICE SUPPLIES` match.
-   Invoice number alone is insufficient because different vendors can
    issue invoices with the same number.
-   A file hash alone is insufficient because two different images can
    represent the same invoice.

### Duplicate scenarios

  -----------------------------------------------------------------------
  Scenario                            Behaviour
  ----------------------------------- -----------------------------------
  Same vendor key, invoice number,    Store the new scan as `duplicate`
  and invoice values                  and link it to the existing
                                      invoice. Do not create another
                                      invoice.

  Same duplicate key but conflicting  Mark the scan `needs_review` with
  date, currency, or amounts          `DUPLICATE_KEY_CONFLICT`. Do not
                                      modify the existing invoice.

  Same filename and file hash         Report it as `unchanged`. Do not
  processed again                     insert another scan or invoice.
  -----------------------------------------------------------------------

## Assumptions

-   Ambiguous dates such as `01/10/2026` are interpreted day-first
    (`DD/MM/YYYY`), consistent with the Indian date convention. When
    both day and month are 12 or below and differ, the report includes a
    `DATE_FORMAT_ASSUMED` warning so the assumption is visible.
-   Amounts support plain numbers, western grouping (for example,
    `1,200.50`), and Indian grouping (for example, `1,20,050.50`).
-   Ambiguous comma formats such as `1,20` are rejected rather than
    guessed.
-   Amounts may have no more than two decimal places, and currency must
    be a three-letter code.
-   Input invoices follow the sample files' `Label: value` layout, with
    one value per line.
-   Original scans are processed before files with a `-copy` suffix,
    allowing the original scan to establish the canonical vendor display
    name.

## Tests

Run the test suite with:

``` bash
python -m pytest -q
```

The project contains **15 tests**. Most use fixed OCR text and therefore
do not depend on the installed Tesseract version. The real-engine test,
`test_real_ocr_on_the_four_sample_images`, is skipped automatically when
Tesseract is unavailable.

  -----------------------------------------------------------------------
  Test file                           Coverage
  ----------------------------------- -----------------------------------
  `tests/test_validation.py`          Field normalization, dates, amounts
                                      in paise, subtotal/tax/total
                                      consistency, exact decimal
                                      arithmetic, and comma handling.

  `tests/test_duplicates.py`          Duplicate linking, idempotent
                                      reruns, conflicting amounts under
                                      the same key, and identical invoice
                                      numbers from different vendors.

  `tests/test_review.py`              Missing or unreadable values, low
                                      OCR confidence, conflicting values,
                                      review-scan traceability, and
                                      file-level failure handling.
  -----------------------------------------------------------------------

## Sample output

The `sample_output/` directory contains artifacts from the supplied
sample invoices:

-   `report.json`: First-run JSON report --- 2 valid invoices, 1
    duplicate, and 1 scan requiring review.
-   `report_second_run.json`: Second-run report showing the files as
    `unchanged`.
-   `run1_console.txt` and `run2_console.txt`: Console output from both
    runs.
-   `invoices.db` and `invoices_dump.sql`: Resulting SQLite database and
    a readable SQL dump.

The resulting database contains **2 invoices and 4 source scans**.

## Project structure

``` text
invoice_import/   CLI, OCR, parsing, validation, database, pipeline, reporting, and models
migrations/       001_init.sql
tests/            Validation, duplicate, review, and test configuration files
sample_invoices/  Four supplied invoice images
sample_output/    JSON reports, console logs, database, and SQL dump
```

## Limitations and possible improvements

Current limitations:

-   The parser supports the sample `Label: value` layout. Invoices with
    tables, line items, or multi-column layouts would require a more
    capable parser.
-   OCR uses a single Tesseract configuration (`--psm 6`) and does not
    currently apply image preprocessing such as deskewing, denoising, or
    upscaling.
-   Confidence matching is based on word text. If a word appears more
    than once, the lower confidence is used, which is conservative but
    not position-specific.
-   The current data model supports one currency per invoice and does
    not store line items.
-   There is no user management, password protection, or dedicated
    concurrent-writer coordination beyond SQLite's locking.
-   The report format is JSON; CSV export is not implemented.

Potential next steps:

-   **Human correction:** Add a `corrections` table containing the scan
    ID, field, corrected value, reviewer, and timestamp. Revalidate
    corrected values before importing them, while preserving the
    original OCR text for auditability. A CLI workflow would be a
    practical first step.
-   **OCR retries:** Add a bounded retry around OCR processing. For
    low-confidence scans, retry with image preprocessing and an
    alternative page segmentation mode before sending the scan for
    review.
-   **Additional formats:** Add CSV export and broader invoice-layout
    support if required.

## AI assistance, time spent, and unfinished work

**AI assistance:** Claude (Anthropic) was used to assist with drafting
the implementation, tests, and this README. The resulting code and
documentation should be reviewed and understood before submission. I am
prepared to explain the design decisions and make a small change during
a follow-up walkthrough.

**Time spent:** \[Enter your actual time spent before submission.\]

**Unfinished work:** A human-correction command, image preprocessing and
OCR retries, CSV export, and support for table-based or line-item
invoice layouts have not been implemented. These are documented as
limitations and potential next steps above.
