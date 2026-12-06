"""Thin wrapper around Tesseract (via pytesseract)."""

from __future__ import annotations

from pathlib import Path

import pytesseract
from PIL import Image

from .models import OcrResult


def check_tesseract(tesseract_cmd: str | None = None) -> str:
    """Return the Tesseract version string or raise RuntimeError with install help."""
    if tesseract_cmd:
        pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
    try:
        return str(pytesseract.get_tesseract_version())
    except pytesseract.TesseractNotFoundError as exc:
        raise RuntimeError(
            "Tesseract OCR was not found. Install it (see README) or pass "
            "--tesseract-cmd /path/to/tesseract."
        ) from exc


def run_ocr(path: Path, psm: int = 6, lang: str = "eng") -> OcrResult:
    """OCR one image. Returns the raw text plus per-word confidences.

    psm 6 = "assume a single uniform block of text", which suits these
    label: value invoices. Text and confidences come from two passes over the
    same image so that the raw text keeps Tesseract's own line layout.
    """
    config = f"--psm {psm}"
    with Image.open(path) as img:
        img = img.convert("L")
        text = pytesseract.image_to_string(img, lang=lang, config=config)
        data = pytesseract.image_to_data(
            img, lang=lang, config=config, output_type=pytesseract.Output.DICT
        )

    words: list[tuple[str, float]] = []
    for word, conf in zip(data["text"], data["conf"]):
        word = word.strip()
        try:
            conf = float(conf)
        except (TypeError, ValueError):
            continue
        if word and conf >= 0:
            words.append((word, conf))
    return OcrResult(text=text, words=words)
