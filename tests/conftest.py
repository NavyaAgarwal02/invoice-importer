import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from invoice_import import db  # noqa: E402
from invoice_import.models import OcrResult  # noqa: E402

VALID_101 = """SYNTHETIC TEST INVOICE
Invoice: TNM-101
Vendor: Acme Office Supplies
Date: 2026-10-01
Currency: INR
Subtotal: 1200.50
Tax: 216.09
Total: 1416.59
"""

# Same invoice, second scan: different case, date format, thousands separators.
COPY_101 = """SYNTHETIC TEST INVOICE
Invoice: TNM-101
Vendor: ACME OFFICE SUPPLIES
Date: 01/10/2026
Currency: INR
Subtotal: 1,200.50
Tax: 216.09
Total: 1,416.59
"""

VALID_102 = """SYNTHETIC TEST INVOICE
Invoice: TNM-102
Vendor: Beta Print Studio
Date: 2026-10-02
Currency: INR
Subtotal: 1500.00
Tax: 270.00
Total: 1770.00
"""

REVIEW_103 = """SYNTHETIC TEST INVOICE
Invoice: TNM-103
Vendor: Gamma Paper Co
Date: [not supplied]
Currency: INR
Subtotal: 1000.00
Tax: 180.00
Total: 11?0.00
"""


@pytest.fixture
def conn(tmp_path):
    connection = db.connect(tmp_path / "test.db")
    yield connection
    connection.close()


@pytest.fixture
def make_dir(tmp_path):
    """Create an input dir of dummy image files and an OCR stub that returns
    fixed text per filename, so tests do not depend on Tesseract."""

    def _make(texts: dict[str, str]):
        input_dir = tmp_path / "scans"
        input_dir.mkdir()
        for name, text in texts.items():
            (input_dir / name).write_bytes(f"fake image bytes for {name}".encode())

        def fake_ocr(path: Path) -> OcrResult:
            value = texts[path.name]
            if isinstance(value, Exception):
                raise value
            return OcrResult(text=value)

        return input_dir, fake_ocr

    return _make
