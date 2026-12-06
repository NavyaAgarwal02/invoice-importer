"""Turn raw OCR text into raw field strings, and normalize single values.

Nothing here guesses. A value that cannot be read with certainty comes back as
(None, problem) so the caller can send the scan to review.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Optional

FIELDS = (
    "invoice_number",
    "vendor",
    "invoice_date",
    "currency",
    "subtotal",
    "tax",
    "total",
)

# "SYNTHETIC TEST INVOICE" has no colon after "Invoice" and does not start
# with a label, so it never matches. ";" is accepted because OCR often reads
# ":" as ";".
_LABELS = {
    "invoice": "invoice_number",
    "invoice no": "invoice_number",
    "invoice no.": "invoice_number",
    "invoice number": "invoice_number",
    "invoice #": "invoice_number",
    "vendor": "vendor",
    "date": "invoice_date",
    "invoice date": "invoice_date",
    "currency": "currency",
    "subtotal": "subtotal",
    "tax": "tax",
    "total": "total",
}
_LINE_RE = re.compile(
    r"^\s*(?P<label>[A-Za-z][A-Za-z .#]*?)\s*[:;]\s*(?P<value>.*?)\s*$",
    re.MULTILINE,
)

_PLACEHOLDERS = {"", "-", "--", "n/a", "na", "null", "none", "unknown", "tbd", "[not supplied]"}

_AMOUNT_RE = re.compile(
    r"^(?:\d+|\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})+,\d{3})(?:\.\d+)?$"
)
_INVOICE_NO_RE = re.compile(r"^[A-Z0-9][A-Z0-9/_.\-]{1,39}$")
_CURRENCY_RE = re.compile(r"^[A-Z]{3}$")


def extract_fields(text: str) -> dict[str, list[str]]:
    """Return every value seen per field. More than one distinct value means
    the document is ambiguous and the validator will flag it."""
    found: dict[str, list[str]] = {f: [] for f in FIELDS}
    for match in _LINE_RE.finditer(text):
        label = " ".join(match.group("label").lower().split())
        field = _LABELS.get(label)
        if field:
            found[field].append(match.group("value"))
    return found


def is_placeholder(value: Optional[str]) -> bool:
    return value is None or value.strip().lower() in _PLACEHOLDERS


def normalize_invoice_number(value: str) -> tuple[Optional[str], Optional[str]]:
    cleaned = value.strip().upper()
    if not _INVOICE_NO_RE.match(cleaned):
        return None, f"'{value}' is not a readable invoice number"
    return cleaned, None


def vendor_key(vendor: str) -> str:
    """Case/whitespace-insensitive key used for duplicate detection."""
    return " ".join(vendor.split()).casefold().rstrip(".,")


def normalize_vendor(value: str) -> tuple[Optional[str], Optional[str]]:
    cleaned = " ".join(value.split())
    if not re.search(r"[A-Za-z]", cleaned):
        return None, f"'{value}' does not look like a vendor name"
    if re.search(r"[?�]", cleaned):
        return None, f"'{value}' contains unreadable characters"
    return cleaned, None


def normalize_currency(value: str) -> tuple[Optional[str], Optional[str]]:
    cleaned = value.strip().upper()
    if not _CURRENCY_RE.match(cleaned):
        return None, f"'{value}' is not a 3-letter currency code"
    return cleaned, None


def parse_amount_to_paise(value: str) -> tuple[Optional[int], Optional[str]]:
    """'1,200.50' -> 120050. Uses Decimal, never float.

    Accepts plain, western (1,200.50) and Indian (1,20,050.50) grouping. A
    comma pattern that could also be a decimal comma ('1,20') is rejected
    rather than guessed.
    """
    cleaned = value.strip()
    if not _AMOUNT_RE.match(cleaned):
        return None, f"'{value}' is not a clearly readable amount"
    try:
        amount = Decimal(cleaned.replace(",", ""))
    except InvalidOperation:
        return None, f"'{value}' is not a valid number"
    if amount != amount.quantize(Decimal("0.01")):
        return None, f"'{value}' has more than 2 decimal places"
    return int((amount * 100).to_integral_exact()), None


def paise_to_str(paise: int) -> str:
    return f"{paise // 100}.{paise % 100:02d}"


def parse_date(value: str) -> tuple[Optional[date], Optional[str], Optional[str]]:
    """Return (date, problem, warning).

    ISO (2026-10-01) is unambiguous. Slash/dash/dot dates are read day-first
    (the Indian convention); when day and month are both <= 12 and differ,
    that is an assumption, so a warning is returned alongside the date.
    """
    cleaned = value.strip()
    parsed: Optional[date] = None
    warning: Optional[str] = None

    iso = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", cleaned)
    day_first = re.match(r"^(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})$", cleaned)
    try:
        if iso:
            parsed = date(int(iso[1]), int(iso[2]), int(iso[3]))
        elif day_first:
            d, m, y = int(day_first[1]), int(day_first[2]), int(day_first[3])
            parsed = date(y, m, d)
            if d <= 12 and m <= 12 and d != m:
                warning = (
                    f"'{value}' read as DD/MM/YYYY ({parsed.isoformat()}); "
                    "MM/DD/YYYY would be a different date"
                )
        else:
            for fmt in ("%d %b %Y", "%d %B %Y"):
                try:
                    parsed = datetime.strptime(cleaned, fmt).date()
                    break
                except ValueError:
                    continue
    except ValueError:
        return None, f"'{value}' is not a real calendar date", None

    if parsed is None:
        return None, f"'{value}' is not a recognised date format", None
    if not 2000 <= parsed.year <= 2100:
        return None, f"'{value}' has an implausible year", None
    return parsed, None, warning


def field_confidence(value: str, words: list[tuple[str, float]]) -> Optional[float]:
    """Lowest Tesseract confidence among the tokens of `value`.

    Tokens are matched by text, so a token that appears twice on the page uses
    the lower score (the conservative choice). None means no confidence data.
    """
    scores = []
    for token in value.split():
        scores.extend(conf for word, conf in words if word == token)
    return min(scores) if scores else None
