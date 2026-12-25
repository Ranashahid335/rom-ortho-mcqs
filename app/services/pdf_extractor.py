"""Hybrid PDF text extraction pipeline using pypdf with tesseract-ocr fallback."""

from __future__ import annotations

import io
import logging
import shutil
from dataclasses import dataclass
from typing import Optional

from PIL import Image, ImageEnhance, ImageOps
from pypdf import PdfReader

from app.config import get_settings

logger = logging.getLogger("rom.pdf_extractor")

MIN_EMBEDDED_CHARS_PER_PAGE = 40


@dataclass
class ExtractionResult:
    full_text: str
    total_pages: int
    pypdf_pages: int
    ocr_pages: int
    extraction_method: str
    ocr_available: bool
    warnings: list[str]


def is_ocr_available() -> bool:
    """Check whether both tesseract-ocr and poppler (pdftoppm) binaries are present."""
    return bool(shutil.which("tesseract") and shutil.which("pdftoppm"))


def _preprocess_for_ocr(img: Image.Image) -> Image.Image:
    """Convert scanned page to crisp grayscale with boosted contrast for better Tesseract accuracy."""
    gray = ImageOps.grayscale(img)
    enhancer = ImageEnhance.Contrast(gray)
    return enhancer.enhance(1.6)


def _ocr_single_page(pdf_bytes: bytes, page_number: int, dpi: int) -> str:
    """Render a 1-indexed PDF page via poppler-utils and run tesseract-ocr."""
    from pdf2image import convert_from_bytes
    import pytesseract

    images = convert_from_bytes(
        pdf_bytes,
        dpi=dpi,
        first_page=page_number,
        last_page=page_number,
        fmt="png",
    )
    if not images:
        return ""
    processed = _preprocess_for_ocr(images[0])
    # PSM 6 assumes a uniform block of text, ideal for exam MCQ sheets
    text = pytesseract.image_to_string(processed, lang="eng", config="--psm 6")
    return (text or "").strip()


def extract_text_from_pdf(
    pdf_bytes: bytes,
    force_ocr: bool = False,
    ocr_dpi: Optional[int] = None,
    max_pages: Optional[int] = None,
) -> ExtractionResult:
    """Extract text page-by-page using pypdf, falling back to tesseract-ocr for scanned pages."""
    settings = get_settings()
    dpi = ocr_dpi or settings.ocr_dpi
    page_limit = max_pages or settings.ocr_max_pages

    warnings: list[str] = []
    ocr_ready = is_ocr_available()

    reader = PdfReader(io.BytesIO(pdf_bytes))
    total_pages = len(reader.pages)
    if total_pages == 0:
        raise ValueError("The uploaded PDF contains zero pages.")

    pages_to_process = min(total_pages, page_limit)
    if total_pages > page_limit:
        warnings.append(
            f"PDF has {total_pages} pages; processed the first {page_limit} pages."
        )

    pypdf_pages = 0
    ocr_pages = 0
    collected: list[str] = []

    for idx in range(pages_to_process):
        page_num = idx + 1
        embedded_text = ""
        if not force_ocr:
            try:
                embedded_text = (reader.pages[idx].extract_text() or "").strip()
            except Exception as exc:
                logger.warning("pypdf failed on page %s: %s", page_num, exc)
                warnings.append(f"pypdf read warning on page {page_num}.")

        non_ws_len = len("".join(embedded_text.split()))
        needs_ocr = force_ocr or (non_ws_len < MIN_EMBEDDED_CHARS_PER_PAGE)

        if needs_ocr:
            if ocr_ready:
                try:
                    ocr_text = _ocr_single_page(pdf_bytes, page_num, dpi)
                    if ocr_text:
                        collected.append(ocr_text)
                        ocr_pages += 1
                        continue
                except Exception as exc:
                    logger.warning("OCR failed on page %s: %s", page_num, exc)
                    warnings.append(f"OCR failed on page {page_num}: {type(exc).__name__}")
            else:
                if page_num == 1 or force_ocr:
                    warnings.append(
                        "tesseract-ocr or poppler-utils is not available on this host; "
                        "used pypdf embedded text only."
                    )

        if embedded_text:
            collected.append(embedded_text)
            pypdf_pages += 1

    if ocr_pages > 0 and pypdf_pages > 0:
        method = "hybrid (pypdf + tesseract-ocr)"
    elif ocr_pages > 0:
        method = "tesseract-ocr"
    else:
        method = "pypdf"

    return ExtractionResult(
        full_text="\n\n".join(collected).strip(),
        total_pages=total_pages,
        pypdf_pages=pypdf_pages,
        ocr_pages=ocr_pages,
        extraction_method=method,
        ocr_available=ocr_ready,
        warnings=list(dict.fromkeys(warnings)),
    )
