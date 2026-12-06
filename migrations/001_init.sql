-- Schema v1. Applied automatically by invoice_import.db.migrate().
--
-- Duplicate key: (vendor_key, invoice_number)
--   invoice_number is upper-cased; vendor_key is the vendor name with
--   whitespace collapsed, case-folded and trailing punctuation removed.
--   So "Acme Office Supplies" and "ACME OFFICE SUPPLIES" are the same vendor,
--   but TNM-101 from another vendor is a different invoice. Invoice numbers
--   alone are only unique per vendor, which is why vendor is part of the key.
--
-- Money is stored as integer paise (1 INR = 100 paise), never as float.

CREATE TABLE invoices (
    id              INTEGER PRIMARY KEY,
    invoice_number  TEXT    NOT NULL,
    vendor          TEXT    NOT NULL,  -- display name, as on the first scan imported
    vendor_key      TEXT    NOT NULL,
    invoice_date    TEXT    NOT NULL
        CHECK (invoice_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    currency        TEXT    NOT NULL CHECK (length(currency) = 3),
    subtotal_paise  INTEGER NOT NULL CHECK (subtotal_paise >= 0),
    tax_paise       INTEGER NOT NULL CHECK (tax_paise >= 0),
    total_paise     INTEGER NOT NULL CHECK (total_paise >= 0),
    created_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    CHECK (subtotal_paise + tax_paise = total_paise),
    UNIQUE (vendor_key, invoice_number)
);

-- One row per scanned file that was processed, including duplicates and scans
-- that need review. Keeps the raw OCR text for every file.
CREATE TABLE source_scans (
    id            INTEGER PRIMARY KEY,
    filename      TEXT    NOT NULL,
    sha256        TEXT    NOT NULL,
    raw_ocr_text  TEXT    NOT NULL,
    status        TEXT    NOT NULL CHECK (status IN ('valid', 'duplicate', 'needs_review')),
    invoice_id    INTEGER REFERENCES invoices (id),
    issues_json   TEXT    NOT NULL DEFAULT '[]',   -- blocking reasons
    warnings_json TEXT    NOT NULL DEFAULT '[]',   -- non-blocking notes
    created_at    TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE (filename, sha256),
    -- a scan is linked to an invoice exactly when it passed validation
    CHECK ((status IN ('valid', 'duplicate')) = (invoice_id IS NOT NULL))
);

CREATE INDEX idx_source_scans_invoice ON source_scans (invoice_id);

-- Every invoice with all of its source scans (originals and duplicates).
CREATE VIEW v_invoice_sources AS
SELECT i.id AS invoice_id, i.vendor_key, i.invoice_number, s.filename, s.status
FROM invoices i
JOIN source_scans s ON s.invoice_id = i.id
ORDER BY i.id, s.id;
