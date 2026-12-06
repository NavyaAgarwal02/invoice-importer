"""Validate extracted fields and build a normalized InvoiceRecord.

All problems are collected (not just the first) so a reviewer sees every
reason at once. A record is only returned when there are no blocking issues.
"""

from __future__ import annotations

from typing import Optional

from . import parsing
from .models import InvoiceRecord, Issue

DEFAULT_MIN_CONFIDENCE = 70.0


def validate(
    extracted: dict[str, list[str]],
    words: Optional[list[tuple[str, float]]] = None,
    min_confidence: float = DEFAULT_MIN_CONFIDENCE,
) -> tuple[Optional[InvoiceRecord], list[Issue], list[Issue]]:
    """Return (record or None, blocking issues, non-blocking warnings)."""
    words = words or []
    issues: list[Issue] = []
    warnings: list[Issue] = []
    values: dict[str, object] = {}

    for name in parsing.FIELDS:
        raw_values = extracted.get(name, [])
        distinct = {v.strip() for v in raw_values}

        if len(distinct) > 1:
            issues.append(
                Issue(name, "AMBIGUOUS_FIELD", f"multiple different values found: {sorted(distinct)}")
            )
            continue
        raw = raw_values[0] if raw_values else None
        if parsing.is_placeholder(raw):
            shown = "label not found" if raw is None else f"value was '{raw}'"
            issues.append(Issue(name, "MISSING_FIELD", f"required field is missing ({shown})"))
            continue

        value, problem = _normalize(name, raw, warnings)
        if problem:
            issues.append(Issue(name, "UNREADABLE_VALUE", problem))
            continue
        values[name] = value

        confidence = parsing.field_confidence(raw, words)
        if confidence is not None and confidence < min_confidence:
            issues.append(
                Issue(
                    name,
                    "LOW_OCR_CONFIDENCE",
                    f"OCR read '{raw}' with confidence {confidence:.0f} "
                    f"(threshold {min_confidence:.0f}); value may be wrong",
                )
            )

    _check_totals(values, issues)

    if issues:
        return None, issues, warnings

    record = InvoiceRecord(
        invoice_number=values["invoice_number"],
        vendor=values["vendor"],
        vendor_key=parsing.vendor_key(values["vendor"]),
        invoice_date=values["invoice_date"],
        currency=values["currency"],
        subtotal_paise=values["subtotal"],
        tax_paise=values["tax"],
        total_paise=values["total"],
    )
    return record, issues, warnings


def _normalize(name: str, raw: str, warnings: list[Issue]):
    if name == "invoice_number":
        return parsing.normalize_invoice_number(raw)
    if name == "vendor":
        return parsing.normalize_vendor(raw)
    if name == "currency":
        return parsing.normalize_currency(raw)
    if name == "invoice_date":
        parsed, problem, warning = parsing.parse_date(raw)
        if warning:
            warnings.append(Issue(name, "DATE_FORMAT_ASSUMED", warning))
        return parsed, problem
    return parsing.parse_amount_to_paise(raw)  # subtotal, tax, total


def _check_totals(values: dict[str, object], issues: list[Issue]) -> None:
    subtotal, tax, total = (values.get(k) for k in ("subtotal", "tax", "total"))
    if subtotal is None or tax is None:
        return
    expected = subtotal + tax
    if total is None:
        # Total is unreadable or missing. Offer the arithmetic result as a hint
        # for the reviewer, but never apply it.
        _add_hint(issues, "total", expected)
        return
    if expected != total:
        issues.append(
            Issue(
                "total",
                "TOTAL_MISMATCH",
                f"subtotal + tax = {parsing.paise_to_str(expected)} "
                f"but total = {parsing.paise_to_str(total)}",
            )
        )


def _add_hint(issues: list[Issue], field_name: str, expected_paise: int) -> None:
    for i, issue in enumerate(issues):
        if issue.field == field_name:
            hint = f" (subtotal + tax = {parsing.paise_to_str(expected_paise)}; candidate only, not applied)"
            issues[i] = Issue(issue.field, issue.code, issue.message + hint)
            return
