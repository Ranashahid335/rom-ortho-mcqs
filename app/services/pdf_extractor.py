"""Hybrid PDF text extraction pipeline using pypdf with tesseract-ocr fallback."""

from __future__ import annotations

import io
import logging
import re
import shutil
from dataclasses import dataclass
from typing import Optional

import pymupdf
from PIL import Image, ImageEnhance, ImageOps
from pypdf import PdfReader

from app.config import get_settings

logger = logging.getLogger("rom.pdf_extractor")

MIN_EMBEDDED_CHARS_PER_PAGE = 40
_QUESTION_ANCHOR_RE = re.compile(r"^\s*(?:Q(?:uestion)?\s*)?(\d{1,3})\s*[.)\-:]\s+")
_EXPLANATION_MARKER_RE = re.compile(r"\b(?:answer|explanation|rationale|discussion)\b", re.IGNORECASE)


@dataclass
class EmbeddedImage:
    page_number: int
    question_number: Optional[int]
    explanation_image: bool
    image_bytes: bytes
    content_type: str
    filename: str


@dataclass
class ExtractionResult:
    full_text: str
    total_pages: int
    pypdf_pages: int
    ocr_pages: int
    extraction_method: str
    ocr_available: bool
    warnings: list[str]
    page_texts: list[str]
    images: list[EmbeddedImage]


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


def extract_embedded_images(pdf_bytes: bytes, max_pages: int) -> list[EmbeddedImage]:
    """Extract sizeable page images and associate each with its nearest question anchor."""
    extracted: list[EmbeddedImage] = []
    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as document:
        for page_index, page in enumerate(document[:max_pages]):
            anchors: list[tuple[int, float]] = []
            markers: list[float] = []
            for block in page.get_text("dict")["blocks"]:
                if block.get("type") != 0:
                    continue
                for line in block.get("lines", []):
                    text = "".join(span["text"] for span in line.get("spans", []))
                    y = float(line["bbox"][1])
                    match = _QUESTION_ANCHOR_RE.match(text)
                    if match:
                        anchors.append((int(match.group(1)), y))
                    if _EXPLANATION_MARKER_RE.search(text):
                        markers.append(y)

            seen_xrefs: set[int] = set()
            for image_info in page.get_images(full=True):
                xref = image_info[0]
                if xref in seen_xrefs:
                    continue
                seen_xrefs.add(xref)
                image = document.extract_image(xref)
                if image["width"] < 100 or image["height"] < 100:
                    continue
                rects = page.get_image_rects(xref)
                if not rects:
                    continue

                image_bytes = image["image"]
                ext = image["ext"].lower()
                content_type = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp"}.get(ext)
                if content_type is None:
                    with Image.open(io.BytesIO(image_bytes)) as pil_image:
                        converted = pil_image.convert("RGBA" if "A" in pil_image.getbands() else "RGB")
                        buffer = io.BytesIO()
                        converted.save(buffer, format="PNG")
                        image_bytes, content_type, ext = buffer.getvalue(), "image/png", "png"

                y_center = (rects[0].y0 + rects[0].y1) / 2
                nearest_anchor = min(anchors, key=lambda anchor: abs(anchor[1] - y_center), default=None)
                question_number = nearest_anchor[0] if nearest_anchor else None
                preceding_markers = [y for y in markers if y <= y_center]
                explanation_image = bool(
                    nearest_anchor
                    and preceding_markers
                    and max(preceding_markers) > nearest_anchor[1]
                )
                extracted.append(
                    EmbeddedImage(
                        page_number=page_index + 1,
                        question_number=question_number,
                        explanation_image=explanation_image,
                        image_bytes=image_bytes,
                        content_type=content_type,
                        filename=f"pdf-page-{page_index + 1}-{xref}.{ext}",
                    )
                )
    return extracted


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
    page_texts: list[str] = []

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
                        page_texts.append(ocr_text)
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
            page_texts.append(embedded_text)
            pypdf_pages += 1
        else:
            page_texts.append("")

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
        page_texts=page_texts,
        images=extract_embedded_images(pdf_bytes, pages_to_process),
    )
