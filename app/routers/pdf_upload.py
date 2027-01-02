"""PDF upload, hybrid pypdf + tesseract-ocr extraction, and bulk MCQ import routes."""

from __future__ import annotations

from collections import defaultdict, deque
import re
from datetime import datetime

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy import desc, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.config import get_settings
from app.database import get_db
from app.models.entities import (
    Category,
    MCQ,
    MCQVersion,
    McqStatus,
    PdfUpload,
    Topic,
    User,
    UserRole,
    utcnow,
)
from app.schemas.dto import PdfBulkImportRequest
from app.services.mcq_parser import parse_mcqs_from_text, question_numbers_from_text
from app.services.image_storage import upload_image_to_supabase
from app.services.pdf_extractor import EmbeddedImage, extract_text_from_pdf, is_ocr_available
from app.services.source_mapping import resolve_mcq_source, source_tags
from app.utils.audit import log_audit
from app.utils.deps import require_editor_or_admin
from app.utils.text_normalize import normalize_mcq_stem

router = APIRouter(prefix="/api/pdf", tags=["pdf"])


def _match_parsed_question(
    image: EmbeddedImage,
    parsed_by_page_number: dict[tuple[int, int], dict],
) -> dict | None:
    if image.question_number is None:
        return None
    return parsed_by_page_number.get((image.page_number, image.question_number))


@router.get("/capabilities")
def pdf_capabilities(_editor: User = Depends(require_editor_or_admin)) -> dict:
    settings = get_settings()
    return {
        "pypdf_available": True,
        "ocr_available": is_ocr_available(),
        "max_upload_mb": settings.max_upload_mb,
        "ocr_dpi": settings.ocr_dpi,
        "ocr_max_pages": settings.ocr_max_pages,
    }


@router.get("/uploads")
def list_uploads(
    db: Session = Depends(get_db),
    _editor: User = Depends(require_editor_or_admin),
) -> list[dict]:
    rows = db.scalars(select(PdfUpload).order_by(desc(PdfUpload.created_at)).limit(40)).all()
    return [
        {
            "id": r.id,
            "filename": r.filename,
            "file_size_bytes": r.file_size_bytes,
            "extraction_method": r.extraction_method,
            "force_ocr": r.force_ocr,
            "total_pages": r.total_pages,
            "pypdf_pages": r.pypdf_pages,
            "ocr_pages": r.ocr_pages,
            "detected_mcq_count": r.detected_mcq_count,
            "imported_mcq_count": r.imported_mcq_count,
            "status": r.status,
            "error_message": r.error_message,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


@router.post("/extract")
async def extract_pdf_mcqs(
    file: UploadFile = File(...),
    force_ocr: bool = Form(default=False),
    db: Session = Depends(get_db),
    editor: User = Depends(require_editor_or_admin),
) -> dict:
    """Upload a PDF, extract text with pypdf + tesseract-ocr, and return staged parsed MCQs."""
    settings = get_settings()
    filename = (file.filename or "upload.pdf").strip()
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files (.pdf) are accepted.")

    pdf_bytes = await file.read()
    if not pdf_bytes:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(pdf_bytes) > settings.max_upload_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds the {settings.max_upload_mb} MB limit.",
        )
    if not pdf_bytes[:10].lstrip().startswith(b"%PDF-"):
        raise HTTPException(status_code=400, detail="Invalid PDF signature. File must be a real PDF.")

    upload_record = PdfUpload(
        filename=filename[:255],
        file_size_bytes=len(pdf_bytes),
        uploaded_by=editor.id,
        force_ocr=force_ocr,
        status="processing",
    )
    db.add(upload_record)
    db.commit()
    db.refresh(upload_record)

    try:
        extraction = extract_text_from_pdf(pdf_bytes, force_ocr=force_ocr)
        cats = db.scalars(select(Category).order_by(Category.display_order)).all()
        slug_to_id = {c.slug: c.id for c in cats}
        parsed_mcqs = parse_mcqs_from_text(extraction.full_text, slug_to_id)
        existing_stems = {
            stem
            for question_text in db.scalars(select(MCQ.question_text)).all()
            if (stem := normalize_mcq_stem(question_text))
        }
        batch_stems: set[str] = set()
        for item in parsed_mcqs:
            stem = normalize_mcq_stem(item["question_text"])
            item["is_duplicate"] = bool(stem and (stem in existing_stems or stem in batch_stems))
            if stem:
                batch_stems.add(stem)
            source_text = f"{filename} {item['question_text']}"
            year_match = re.search(r"\b(19\d{2}|20\d{2}|21\d{2})\b", source_text)
            item["exam_source"] = filename.rsplit(".", 1)[0][:160]
            item["exam_year"] = int(year_match.group(1)) if year_match else None
            item["reference_book"] = None
            item["book_edition"] = None
            item["chapter_page"] = None
            item["author"] = None
            item["reviewer"] = None
            warnings = []
            if not item["answer_detected"]:
                warnings.append("Correct answer was not detected; verify before import.")
            if len(item["options"]) < 4:
                warnings.append(f"Only {len(item['options'])} answer options were detected.")
            if not item["explanation"]:
                warnings.append("No explanation was detected.")
            if not item["exam_year"]:
                warnings.append("Exam year was not detected from the filename or question.")
            if item["suggested_category_id"] is None:
                warnings.append("Category could not be matched automatically; choose a category before import.")
            item["validation_warnings"] = warnings

        question_pages: dict[int, deque[int]] = defaultdict(deque)
        for page_number, page_text in enumerate(extraction.page_texts, start=1):
            for question_number in question_numbers_from_text(page_text):
                question_pages[question_number].append(page_number)
        for item in parsed_mcqs:
            pages = question_pages[item["question_number"]]
            item["page_number"] = pages.popleft() if pages else None

        parsed_by_page_number = {
            (item["page_number"], item["question_number"]): item
            for item in parsed_mcqs
            if item["page_number"] is not None
        }

        unmatched_image_count = 0
        for image in extraction.images:
            target = _match_parsed_question(image, parsed_by_page_number)
            if target is None:
                unmatched_image_count += 1
                continue
            image_field = "explanation_image_url" if image.explanation_image else "question_image_url"
            if target.get(image_field):
                unmatched_image_count += 1
                continue
            image_url = await run_in_threadpool(
                upload_image_to_supabase,
                image.image_bytes,
                image.filename,
                image.content_type,
            )
            target[image_field] = image_url

        extraction_warnings = list(extraction.warnings)
        if unmatched_image_count:
            extraction_warnings.append(
                f"{unmatched_image_count} extracted image(s) could not be attached to a unique matching question and were not imported."
            )

        upload_record.extraction_method = extraction.extraction_method
        upload_record.total_pages = extraction.total_pages
        upload_record.pypdf_pages = extraction.pypdf_pages
        upload_record.ocr_pages = extraction.ocr_pages
        upload_record.detected_mcq_count = len(parsed_mcqs)
        upload_record.status = "completed"
        upload_record.extracted_text_preview = extraction.full_text[:12000]
        db.commit()

        log_audit(
            db,
            action="pdf_extracted",
            actor=editor,
            target_type="pdf_upload",
            target_id=upload_record.id,
            details={
                "filename": upload_record.filename,
                "method": extraction.extraction_method,
                "detected_mcqs": len(parsed_mcqs),
            },
        )

        return {
            "upload_id": upload_record.id,
            "filename": upload_record.filename,
            "extraction_method": extraction.extraction_method,
            "ocr_available": extraction.ocr_available,
            "total_pages": extraction.total_pages,
            "pypdf_pages": extraction.pypdf_pages,
            "ocr_pages": extraction.ocr_pages,
            "warnings": extraction_warnings,
            "detected_mcq_count": len(parsed_mcqs),
            "parsed_mcqs": parsed_mcqs,
            "raw_text_preview": extraction.full_text[:8000],
        }
    except Exception as exc:
        upload_record.status = "failed"
        upload_record.error_message = str(exc)[:500]
        db.commit()
        raise HTTPException(
            status_code=422,
            detail=f"PDF extraction failed: {exc}",
        )


@router.post("/import", status_code=status.HTTP_201_CREATED)
def import_staged_mcqs(
    payload: PdfBulkImportRequest,
    db: Session = Depends(get_db),
    editor: User = Depends(require_editor_or_admin),
) -> dict:
    """Persist editor-reviewed MCQs extracted from a PDF into PostgreSQL."""
    upload = db.scalar(select(PdfUpload).where(PdfUpload.id == payload.upload_id))
    if not upload:
        raise HTTPException(status_code=404, detail="PDF upload record not found.")
    if not payload.items:
        raise HTTPException(status_code=400, detail="No MCQs selected for import.")

    editor_is_admin = editor.role == UserRole.SUPER_ADMIN
    existing_stems = {
        stem
        for question_text in db.scalars(select(MCQ.question_text)).all()
        if (stem := normalize_mcq_stem(question_text))
    }
    batch_stems = set(existing_stems)
    imported = 0
    skipped_duplicates = 0

    for row_number, item in enumerate(payload.items, start=1):
        stem = normalize_mcq_stem(item.question_text)
        is_duplicate = bool(stem and stem in batch_stems)
        if stem:
            batch_stems.add(stem)
        if not item.selected:
            if is_duplicate:
                skipped_duplicates += 1
            continue
        try:
            category_id, source, source_section = resolve_mcq_source(
                db, item.source_id, item.source_section_id, item.category_id
            )
        except HTTPException as exc:
            detail = exc.detail
            raise HTTPException(
                status_code=422,
                detail=f"Selected MCQ row {row_number}: {detail}",
            ) from exc
        if item.topic_id is not None:
            topic = db.get(Topic, item.topic_id)
            if not topic or topic.category_id != category_id:
                raise HTTPException(
                    status_code=422,
                    detail=f"Selected MCQ row {row_number} has a topic that does not belong to category_id {category_id}.",
                )
        if is_duplicate and not item.allow_duplicate:
            skipped_duplicates += 1
            continue
        cleaned_opts = {
            k.strip().upper(): (v or "").strip()
            for k, v in item.options.items()
            if (v or "").strip()
        }
        if len(cleaned_opts) < 2:
            continue
        correct = item.correct_option.strip().upper()
        if correct not in cleaned_opts:
            correct = next(iter(cleaned_opts.keys()))

        publication_status = (
            "published" if editor_is_admin and item.status.value == "published" else "pending"
        )
        mcq = MCQ(
                category_id=category_id,
                source_id=source.id if source else None,
                source_section_id=source_section.id if source_section else None,
                reference_detail=(item.reference_detail or "").strip() or None,
                topic_id=item.topic_id,
                question_text=item.question_text.strip(),
                options=cleaned_opts,
                correct_option=correct,
                explanation=(item.explanation or "").strip(),
                reference=(item.reference or f"Imported from {upload.filename}")[:255],
                question_image_url=item.question_image_url,
                explanation_image_url=item.explanation_image_url,
                difficulty=item.difficulty,
                status=McqStatus.PUBLISHED if publication_status == "published" else McqStatus.DRAFT,
                tags=source_tags(["pdf-import"], source, source_section),
                option_a_explanation=item.option_a_explanation,
                option_b_explanation=item.option_b_explanation,
                option_c_explanation=item.option_c_explanation,
                option_d_explanation=item.option_d_explanation,
                option_e_explanation=item.option_e_explanation,
                subtopic=item.subtopic,
                reference_book=item.reference_book,
                book_edition=item.book_edition,
                chapter_page=item.chapter_page,
                exam_source=item.exam_source,
                exam_year=item.exam_year,
                author=item.author or editor.full_name,
                reviewer=editor.full_name if publication_status == "published" else None,
                publication_status=publication_status,
                submitted_at=utcnow() if publication_status == "pending" else None,
                reviewed_at=utcnow() if publication_status == "published" else None,
                published_at=utcnow() if publication_status == "published" else None,
                source_pdf_id=upload.id,
                created_by=editor.id,
                updated_by=editor.id,
            )
        db.add(mcq)
        db.flush()
        db.add(
            MCQVersion(
                mcq_id=mcq.id,
                version_number=1,
                snapshot={
                    column.name: (
                        getattr(mcq, column.name).value
                        if hasattr(getattr(mcq, column.name), "value")
                        else getattr(mcq, column.name).isoformat()
                        if isinstance(getattr(mcq, column.name), datetime)
                        else getattr(mcq, column.name)
                    )
                    for column in MCQ.__table__.columns
                    if column.name not in {"id", "created_at", "updated_at"}
                },
                changed_by=editor.id,
            )
        )
        imported += 1

    upload.imported_mcq_count = (upload.imported_mcq_count or 0) + imported
    db.commit()

    log_audit(
        db,
        action="pdf_mcqs_imported",
        actor=editor,
        target_type="pdf_upload",
        target_id=upload.id,
        details={"imported_count": imported, "filename": upload.filename},
    )
    return {
        "upload_id": upload.id,
        "imported_count": imported,
        "skipped_duplicates": skipped_duplicates,
        "total_imported_from_pdf": upload.imported_mcq_count,
    }
