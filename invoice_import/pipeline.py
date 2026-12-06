"""Directory -> OCR -> parse -> validate -> store. One bad file never stops the rest."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Callable

from . import db, parsing, validation
from .models import OcrResult, ScanResult

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}

OcrFn = Callable[[Path], OcrResult]


def list_images(input_dir: Path) -> list[Path]:
    """Image files in the directory (not recursive). Originals sort before
    their '-copy' scans so the first scan imported is the original."""
    files = [p for p in input_dir.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES]
    return sorted(files, key=lambda p: (p.stem.lower().removesuffix("-copy"), p.stem.lower().endswith("-copy")))


def process_file(
    path: Path,
    conn,
    ocr_fn: OcrFn,
    min_confidence: float = validation.DEFAULT_MIN_CONFIDENCE,
) -> ScanResult:
    result = ScanResult(filename=path.name)
    try:
        result.sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
        ocr = ocr_fn(path)
        result.raw_ocr_text = ocr.text

        extracted = parsing.extract_fields(ocr.text)
        result.extracted = {k: v[0] if len(v) == 1 else v for k, v in extracted.items() if v}
        result.record, result.issues, result.warnings = validation.validate(
            extracted, ocr.words, min_confidence
        )
        db.store_scan(conn, result)
    except Exception as exc:  # noqa: BLE001 - isolate any per-file failure
        result.status = "error"
        result.db_action = "not_stored"
        result.record = None
        result.error = f"{type(exc).__name__}: {exc}"
    return result


def process_directory(
    input_dir: Path,
    conn,
    ocr_fn: OcrFn,
    min_confidence: float = validation.DEFAULT_MIN_CONFIDENCE,
) -> list[ScanResult]:
    return [process_file(p, conn, ocr_fn, min_confidence) for p in list_images(input_dir)]
