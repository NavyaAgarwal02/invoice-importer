BEGIN TRANSACTION;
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
INSERT INTO "invoices" VALUES(1,'TNM-101','Acme Office Supplies','acme office supplies','2026-10-01','INR',120050,21609,141659,'2026-12-06T09:10:46Z');
INSERT INTO "invoices" VALUES(2,'TNM-102','Beta Print Studio','beta print studio','2026-10-02','INR',150000,27000,177000,'2026-12-06T09:10:47Z');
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
INSERT INTO "source_scans" VALUES(1,'invoice-101.png','9bf161d252777f970072379dec312b080e54b1263272395dbb9ed3612c0b38ca','SYNTHETIC TEST INVOICE
Invoice: TNM-101

Vendor: Acme Office Supplies
Date: 2026-10-01

Currency: INR

Subtotal: 1200.50

Tax: 216.09

Total: 1416.59
','valid',1,'[]','[]','2026-12-06T09:10:46Z');
INSERT INTO "source_scans" VALUES(2,'invoice-101-copy.png','0a1ab137d9830cab38378b364554f1a232466a3622b4575463551c13c8ddc1c2','SYNTHETIC TEST INVOICE
Invoice: TNM-101

Vendor: ACME OFFICE SUPPLIES
Date: 01/10/2026

Currency: INR

Subtotal: 1,200.50

Tax: 216.09

Total: 1,416.59
','duplicate',1,'[]','[{"field": "invoice_date", "code": "DATE_FORMAT_ASSUMED", "message": "''01/10/2026'' read as DD/MM/YYYY (2026-10-01); MM/DD/YYYY would be a different date"}]','2026-12-06T09:10:46Z');
INSERT INTO "source_scans" VALUES(3,'invoice-102.png','12bd2a740feb5573ac69414f5ac1d28fe344fe3062875478dfcff64f891c531c','SYNTHETIC TEST INVOICE
Invoice: TNM-102

Vendor: Beta Print Studio
Date: 2026-10-02
Currency: INR

Subtotal: 1500.00

Tax: 270.00

Total: 1770.00
','valid',2,'[]','[]','2026-12-06T09:10:47Z');
INSERT INTO "source_scans" VALUES(4,'invoice-103-review.png','220bbf4b48801265b05ea44e8a1c115a6e33714a9cf1502c9d96f97c344eb020','SYNTHETIC TEST INVOICE
Invoice: TNM-103
Vendor: Gamma Paper Co
Date: [not supplied]
Currency: INR
Subtotal: 1000.00

Tax: 180.00

Total: 1170.00
','needs_review',NULL,'[{"field": "invoice_date", "code": "MISSING_FIELD", "message": "required field is missing (value was ''[not supplied]'')"}, {"field": "total", "code": "LOW_OCR_CONFIDENCE", "message": "OCR read ''1170.00'' with confidence 14 (threshold 70); value may be wrong"}, {"field": "total", "code": "TOTAL_MISMATCH", "message": "subtotal + tax = 1180.00 but total = 1170.00"}]','[]','2026-12-06T09:10:47Z');
CREATE INDEX idx_source_scans_invoice ON source_scans (invoice_id);
CREATE VIEW v_invoice_sources AS
SELECT i.id AS invoice_id, i.vendor_key, i.invoice_number, s.filename, s.status
FROM invoices i
JOIN source_scans s ON s.invoice_id = i.id
ORDER BY i.id, s.id;
COMMIT;
