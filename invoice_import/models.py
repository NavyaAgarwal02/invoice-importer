"""Plain data containers shared by the pipeline stages."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Optional


@dataclass
class OcrResult:
    text: str
    # (word, confidence 0-100) pairs from Tesseract. Empty when unknown
    # (for example in tests that supply fixed OCR text).
    words: list[tuple[str, float]] = field(default_factory=list)


@dataclass(frozen=True)
class Issue:
    """One reason a scan needs a human, or a note that does not block import."""

    field: str
    code: str
    message: str

    def to_dict(self) -> dict:
        return {"field": self.field, "code": self.code, "message": self.message}


@dataclass(frozen=True)
class InvoiceRecord:
    """Normalized, validated invoice. Money is integer paise, never float."""

    invoice_number: str
    vendor: str
    vendor_key: str
    invoice_date: date
    currency: str
    subtotal_paise: int
    tax_paise: int
    total_paise: int


@dataclass
class ScanResult:
    filename: str
    sha256: str = ""
    raw_ocr_text: str = ""
    extracted: dict = field(default_factory=dict)  # raw strings per field
    record: Optional[InvoiceRecord] = None
    # valid | duplicate | needs_review | error
    status: str = "error"
    issues: list[Issue] = field(default_factory=list)  # reasons (block import)
    warnings: list[Issue] = field(default_factory=list)  # notes (do not block)
    # inserted | linked_duplicate | stored_for_review | unchanged | not_stored
    db_action: str = "not_stored"
    invoice_id: Optional[int] = None
    error: Optional[str] = None
