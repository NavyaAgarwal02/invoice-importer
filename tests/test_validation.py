"""Valid-field extraction, normalization and validation."""

from invoice_import import parsing, validation

from conftest import COPY_101, VALID_101


def _validate(text, words=None):
    return validation.validate(parsing.extract_fields(text), words)


def test_valid_invoice_is_normalized_to_paise():
    record, issues, warnings = _validate(VALID_101)

    assert issues == [] and warnings == []
    assert record.invoice_number == "TNM-101"
    assert record.vendor == "Acme Office Supplies"
    assert record.invoice_date.isoformat() == "2026-10-01"
    assert record.currency == "INR"
    assert (record.subtotal_paise, record.tax_paise, record.total_paise) == (120050, 21609, 141659)


def test_second_scan_formats_normalize_to_same_values():
    original, _, _ = _validate(VALID_101)
    copy, _, warnings = _validate(COPY_101)

    assert copy.invoice_date == original.invoice_date  # 01/10/2026 read day-first
    assert copy.total_paise == original.total_paise  # "1,416.59" == "1416.59"
    assert copy.vendor_key == original.vendor_key  # case-insensitive vendor key
    # day-first is an assumption, so it must be reported, not silent
    assert [w.code for w in warnings] == ["DATE_FORMAT_ASSUMED"]


def test_subtotal_plus_tax_must_equal_total():
    text = VALID_101.replace("Total: 1416.59", "Total: 1416.60")
    record, issues, _ = _validate(text)

    assert record is None
    assert [i.code for i in issues] == ["TOTAL_MISMATCH"]
    assert "1416.59" in issues[0].message


def test_amounts_use_exact_decimal_math():
    # 0.10 + 0.20 is 0.30000000000000004 in binary floating point.
    text = VALID_101.replace("1200.50", "0.10").replace("216.09", "0.20").replace("1416.59", "0.30")
    record, issues, _ = _validate(text)

    assert issues == []
    assert record.subtotal_paise + record.tax_paise == record.total_paise == 30


def test_indian_and_western_grouping_accepted_but_decimal_comma_rejected():
    assert parsing.parse_amount_to_paise("1,20,050.50") == (12005050, None)
    assert parsing.parse_amount_to_paise("1,200.50") == (120050, None)
    value, problem = parsing.parse_amount_to_paise("1,20")  # 1.20 or 120? don't guess
    assert value is None and problem
