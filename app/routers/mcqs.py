"""MCQ Bank, Practice Mode, Bookmarks, and Editor/Admin CRUD endpoints."""

from __future__ import annotations

import csv
import io
from typing import Optional

import httpx
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy import Text, desc, func, literal_column, or_, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.database import get_db
from app.models.entities import (
    Bookmark,
    Category,
    DifficultyLevel,
    MCQ,
    McqSource,
    McqSourceSection,
    MCQReport,
    MCQVersion,
    McqStatus,
    PracticeRecord,
    Topic,
    User,
    UserRole,
    utcnow,
)
from app.schemas.dto import (
    MCQReportCreate,
    MCQReportResolution,
    MCQReviewRequest,
    McqCreate,
    McqUpdate,
    PracticeAnswerRequest,
)
from app.services.image_storage import upload_image_to_supabase
from app.services.source_mapping import resolve_mcq_source, source_tags
from app.utils.audit import log_audit
from app.utils.deps import get_current_user, require_editor_or_admin, require_super_admin
from app.utils.text_normalize import normalize_mcq_stem

router = APIRouter(prefix="/api/mcqs", tags=["mcqs"])


def _serialize_mcq(
    mcq: MCQ,
    cat_map: dict[int, Category],
    bookmarked_ids: set[str],
    include_answer: bool = True,
    in_revision: bool = False,
) -> dict:
    cat = cat_map.get(mcq.category_id)
    data = {
        "id": mcq.id,
        "category_id": mcq.category_id,
        "category_name": cat.name if cat else "Unknown",
        "category_code": cat.short_code if cat else "ORT",
        "question_text": mcq.question_text,
        "question_image_url": mcq.question_image_url,
        "explanation_image_url": mcq.explanation_image_url,
        "options": mcq.options,
        "difficulty": mcq.difficulty.value,
        "status": mcq.status.value,
        "tags": mcq.tags or [],
        "reference": mcq.reference,
        "reference_detail": mcq.reference_detail,
        "source_id": mcq.source_id,
        "source_name": mcq.source.name if mcq.source else None,
        "source_section_id": mcq.source_section_id,
        "source_section_name": mcq.source_section.name if mcq.source_section else None,
        "option_explanations": {
            "A": mcq.option_a_explanation,
            "B": mcq.option_b_explanation,
            "C": mcq.option_c_explanation,
            "D": mcq.option_d_explanation,
            "E": mcq.option_e_explanation,
        },
        "subtopic": mcq.subtopic,
        "topic_id": mcq.topic_id,
        "reference_book": mcq.reference_book,
        "book_edition": mcq.book_edition,
        "chapter_page": mcq.chapter_page,
        "exam_source": mcq.exam_source,
        "exam_year": mcq.exam_year,
        "author": mcq.author,
        "reviewer": mcq.reviewer,
        "publication_status": mcq.publication_status or (
            "published" if mcq.status == McqStatus.PUBLISHED else "draft"
        ),
        "submitted_at": mcq.submitted_at.isoformat() if mcq.submitted_at else None,
        "reviewed_at": mcq.reviewed_at.isoformat() if mcq.reviewed_at else None,
        "published_at": mcq.published_at.isoformat() if mcq.published_at else None,
        "is_bookmarked": mcq.id in bookmarked_ids,
        "in_revision": in_revision,
        "created_at": mcq.created_at.isoformat() if mcq.created_at else None,
        "updated_at": mcq.updated_at.isoformat() if mcq.updated_at else None,
    }
    if include_answer:
        data["correct_option"] = mcq.correct_option
        data["explanation"] = mcq.explanation
    return data


def _snapshot_mcq(mcq: MCQ) -> dict:
    snapshot = {}
    for column in MCQ.__table__.columns:
        if column.name in {"id", "created_at", "updated_at"}:
            continue
        value = getattr(mcq, column.name)
        if isinstance(value, (DifficultyLevel, McqStatus)):
            value = value.value
        elif hasattr(value, "isoformat"):
            value = value.isoformat()
        snapshot[column.name] = value
    return snapshot


def _save_mcq_version(db: Session, mcq: MCQ, actor: User) -> None:
    latest = db.scalar(
        select(func.max(MCQVersion.version_number)).where(MCQVersion.mcq_id == mcq.id)
    ) or 0
    db.add(
        MCQVersion(
            mcq_id=mcq.id,
            version_number=latest + 1,
            snapshot=_snapshot_mcq(mcq),
            changed_by=actor.id,
        )
    )


def _publication_filter():
    return or_(
        MCQ.publication_status == "published",
        (MCQ.publication_status.is_(None)) & (MCQ.status == McqStatus.PUBLISHED),
    )


def _cat_map(db: Session) -> dict[int, Category]:
    return {c.id: c for c in db.scalars(select(Category)).all()}


def _bookmarked_set(db: Session, user_id: str) -> set[str]:
    return set(db.scalars(select(Bookmark.mcq_id).where(Bookmark.user_id == user_id)).all())


@router.post("/upload-image")
async def upload_mcq_image(
    file: UploadFile = File(...),
    _editor: User = Depends(require_editor_or_admin),
) -> dict:
    if file.content_type not in {"image/png", "image/jpeg", "image/webp"}:
        raise HTTPException(status_code=400, detail="Only PNG, JPEG, and WebP images are accepted.")
    file_bytes = await file.read()
    if not file_bytes:
        raise HTTPException(status_code=400, detail="Uploaded image is empty.")
    if len(file_bytes) > 10 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Image must be 10 MB or smaller.")
    try:
        url = await run_in_threadpool(
            upload_image_to_supabase,
            file_bytes,
            file.filename or "image",
            file.content_type,
        )
    except (httpx.HTTPError, RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=502, detail=f"Image upload failed: {exc}") from exc
    return {"url": url}


@router.get("")
def list_mcqs(
    category_id: Optional[int] = None,
    difficulty: Optional[DifficultyLevel] = None,
    status_filter: Optional[McqStatus] = Query(default=None, alias="status"),
    publication_status: Optional[str] = Query(default=None, pattern="^(draft|pending|published)$"),
    topic_id: Optional[int] = None,
    subtopic: Optional[str] = None,
    reference_search: Optional[str] = None,
    exam_source: Optional[str] = None,
    exam_year: Optional[int] = Query(default=None, ge=1900, le=2200),
    author: Optional[str] = None,
    reviewer: Optional[str] = None,
    diagnosis: Optional[str] = None,
    classification: Optional[str] = None,
    sort_by: str = Query(default="date", pattern="^(date|updated|difficulty)$"),
    sort_order: str = Query(default="desc", pattern="^(asc|desc)$"),
    search: Optional[str] = None,
    bookmarked_only: bool = False,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    is_privileged = current_user.role in (UserRole.SUPER_ADMIN, UserRole.AUTHORIZED_EDITOR)
    bookmarked_ids = _bookmarked_set(db, current_user.id)

    stmt = select(MCQ)
    if not is_privileged:
        stmt = stmt.where(_publication_filter())
    if status_filter:
        stmt = stmt.where(MCQ.status == status_filter)
    if publication_status:
        if publication_status == "published":
            stmt = stmt.where(_publication_filter())
        else:
            stmt = stmt.where(
                MCQ.publication_status == publication_status
                if publication_status == "pending"
                else or_(
                    MCQ.publication_status == "draft",
                    (MCQ.publication_status.is_(None)) & (MCQ.status == McqStatus.DRAFT),
                )
            )

    if category_id:
        stmt = stmt.where(MCQ.category_id == category_id)
    if difficulty:
        stmt = stmt.where(MCQ.difficulty == difficulty)
    if topic_id:
        stmt = stmt.where(MCQ.topic_id == topic_id)
    if subtopic and subtopic.strip():
        stmt = stmt.where(MCQ.subtopic.ilike(f"%{subtopic.strip()}%"))
    if reference_search and reference_search.strip():
        pattern = f"%{reference_search.strip()}%"
        stmt = stmt.where(
            or_(
                MCQ.reference.ilike(pattern),
                MCQ.reference_book.ilike(pattern),
                MCQ.book_edition.ilike(pattern),
                MCQ.chapter_page.ilike(pattern),
            )
        )
    if exam_source and exam_source.strip():
        stmt = stmt.where(MCQ.exam_source.ilike(f"%{exam_source.strip()}%"))
    if exam_year:
        stmt = stmt.where(MCQ.exam_year == exam_year)
    if author and author.strip():
        stmt = stmt.where(MCQ.author.ilike(f"%{author.strip()}%"))
    if reviewer and reviewer.strip():
        stmt = stmt.where(MCQ.reviewer.ilike(f"%{reviewer.strip()}%"))
    for metadata_term in (diagnosis, classification):
        if metadata_term and metadata_term.strip():
            pattern = f"%{metadata_term.strip()}%"
            stmt = stmt.where(
                or_(
                    MCQ.question_text.ilike(pattern),
                    MCQ.explanation.ilike(pattern),
                    MCQ.options.cast(Text).ilike(pattern),
                    MCQ.tags.cast(Text).ilike(pattern),
                    MCQ.subtopic.ilike(pattern),
                )
            )
    if search and search.strip():
        if db.bind and db.bind.dialect.name == "postgresql":
            stmt = stmt.where(
                literal_column("mcqs.search_vector").op("@@")(
                    func.websearch_to_tsquery("english", search.strip())
                )
            )
        else:
            pattern = f"%{search.strip()}%"
            stmt = stmt.where(
                or_(
                    MCQ.question_text.ilike(pattern),
                    MCQ.explanation.ilike(pattern),
                    MCQ.reference.ilike(pattern),
                    MCQ.reference_book.ilike(pattern),
                    MCQ.book_edition.ilike(pattern),
                    MCQ.chapter_page.ilike(pattern),
                    MCQ.exam_source.ilike(pattern),
                    MCQ.options.cast(Text).ilike(pattern),
                    MCQ.tags.cast(Text).ilike(pattern),
                    MCQ.option_a_explanation.ilike(pattern),
                    MCQ.option_b_explanation.ilike(pattern),
                    MCQ.option_c_explanation.ilike(pattern),
                    MCQ.option_d_explanation.ilike(pattern),
                    MCQ.option_e_explanation.ilike(pattern),
                )
            )
    if bookmarked_only:
        if not bookmarked_ids:
            return {"items": [], "total": 0, "page": page, "page_size": page_size, "pages": 0}
        stmt = stmt.where(MCQ.id.in_(bookmarked_ids))

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    sort_column = {
        "date": MCQ.created_at,
        "updated": MCQ.updated_at,
        "difficulty": MCQ.difficulty,
    }[sort_by]
    sort_expression = sort_column.desc() if sort_order == "desc" else sort_column.asc()
    rows = db.scalars(
        stmt.order_by(sort_expression, desc(MCQ.id))
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    cats = _cat_map(db)
    pages = (total + page_size - 1) // page_size if total else 0
    return {
        "items": [_serialize_mcq(m, cats, bookmarked_ids, include_answer=True) for m in rows],
        "total": int(total),
        "page": page,
        "page_size": page_size,
        "pages": pages,
    }


@router.get("/practice-session")
def get_practice_session(
    category_ids: Optional[str] = None,
    source_id: Optional[str] = None,
    source_section_id: Optional[str] = None,
    difficulty: Optional[DifficultyLevel] = None,
    count: int = Query(default=15, ge=1, le=100),
    mode: str = Query(default="all", pattern="^(all|bookmarked|incorrect|revision)$"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Fetch randomized published MCQs for interactive Practice Mode."""
    bookmarked_ids = _bookmarked_set(db, current_user.id)
    stmt = select(MCQ).where(MCQ.status == McqStatus.PUBLISHED)
    if source_id:
        stmt = stmt.where(MCQ.source_id == source_id)
    if source_section_id:
        stmt = stmt.where(MCQ.source_section_id == source_section_id)

    revision_order: dict[str, int] | None = None
    revision_ids: set[str]
    if mode == "revision":
        from app.models.learning import UserMcqSpacedRepetition

        ordered_revision_ids = list(
            dict.fromkeys(
                db.scalars(
                    select(UserMcqSpacedRepetition.mcq_id)
                    .where(UserMcqSpacedRepetition.user_id == str(current_user.id))
                    .order_by(
                        desc(UserMcqSpacedRepetition.next_review_at),
                        desc(UserMcqSpacedRepetition.updated_at),
                    )
                ).all()
            )
        )
        if not ordered_revision_ids:
            return {"items": [], "total": 0}
        revision_order = {
            mcq_id: index for index, mcq_id in enumerate(ordered_revision_ids)
        }
        revision_ids = set(ordered_revision_ids)
        stmt = stmt.where(MCQ.id.in_(revision_ids))
        if difficulty:
            stmt = stmt.where(MCQ.difficulty == difficulty)
    else:
        from app.models.learning import UserMcqSpacedRepetition

        revision_ids = set(
            db.scalars(
                select(UserMcqSpacedRepetition.mcq_id).where(
                    UserMcqSpacedRepetition.user_id == str(current_user.id)
                )
            ).all()
        )
        if category_ids:
            try:
                ids = [x.strip() for x in category_ids.split(",") if x.strip()]
                if ids:
                    stmt = stmt.where(MCQ.category_id.in_(ids))
            except ValueError:
                raise HTTPException(status_code=400, detail="Invalid category_ids format.")

        if difficulty:
            stmt = stmt.where(MCQ.difficulty == difficulty)

    if mode == "bookmarked":
        if not bookmarked_ids:
            return {"items": [], "total": 0}
        stmt = stmt.where(MCQ.id.in_(bookmarked_ids))
    elif mode == "incorrect":
        # Fetch MCQs where the user's most recent attempt was incorrect
        sub = db.execute(
            select(PracticeRecord.mcq_id, PracticeRecord.is_correct)
            .where(PracticeRecord.user_id == current_user.id)
            .order_by(desc(PracticeRecord.answered_at))
        ).all()
        latest_status: dict[str, bool] = {}
        for mid, is_corr in sub:
            if mid not in latest_status:
                latest_status[mid] = bool(is_corr)
        wrong_ids = [mid for mid, ok in latest_status.items() if not ok]
        if not wrong_ids:
            return {"items": [], "total": 0}
        stmt = stmt.where(MCQ.id.in_(wrong_ids))

    if revision_order is not None:
        rows = db.scalars(stmt).all()
        rows.sort(key=lambda mcq: revision_order[mcq.id])
        rows = rows[:count]
    else:
        # PostgreSQL RANDOM() ordering
        rows = db.scalars(stmt.order_by(func.random()).limit(count)).all()
    cats = _cat_map(db)
    return {
        "items": [
            _serialize_mcq(
                m,
                cats,
                bookmarked_ids,
                include_answer=True,
                in_revision=m.id in revision_ids,
            )
            for m in rows
        ],
        "total": len(rows),
    }


@router.post("/practice-answer")
def record_practice_answer(
    payload: PracticeAnswerRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Persist a practice answer for mastery tracking & wrong-answer review."""
    mcq = db.scalar(select(MCQ).where(MCQ.id == payload.mcq_id))
    if not mcq:
        raise HTTPException(status_code=404, detail="MCQ not found.")
    selected = payload.selected_option.strip().upper()
    if selected not in {option.upper() for option in (mcq.options or {})}:
        raise HTTPException(status_code=400, detail="Selected option is not valid for this question.")
    is_correct = selected == mcq.correct_option.upper()

    rec = PracticeRecord(
        user_id=current_user.id,
        mcq_id=mcq.id,
        category_id=mcq.category_id,
        selected_option=selected,
        is_correct=is_correct,
    )
    db.add(rec)
    db.commit()

    return {
        "mcq_id": mcq.id,
        "selected_option": selected,
        "correct_option": mcq.correct_option,
        "is_correct": is_correct,
        "explanation": mcq.explanation,
        "question_image_url": mcq.question_image_url,
        "explanation_image_url": mcq.explanation_image_url,
        "reference": mcq.reference,
        "option_explanations": {
            "A": mcq.option_a_explanation,
            "B": mcq.option_b_explanation,
            "C": mcq.option_c_explanation,
            "D": mcq.option_d_explanation,
            "E": mcq.option_e_explanation,
        },
    }


@router.post("/{mcq_id}/bookmark")
def toggle_bookmark(
    mcq_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    mcq = db.scalar(select(MCQ).where(MCQ.id == mcq_id))
    if not mcq:
        raise HTTPException(status_code=404, detail="MCQ not found.")

    existing = db.scalar(
        select(Bookmark).where(Bookmark.user_id == current_user.id, Bookmark.mcq_id == mcq_id)
    )
    if existing:
        db.delete(existing)
        db.commit()
        return {"mcq_id": mcq_id, "bookmarked": False}

    db.add(Bookmark(user_id=current_user.id, mcq_id=mcq_id))
    db.commit()
    return {"mcq_id": mcq_id, "bookmarked": True}


@router.get("/export/csv")
def export_mcqs_csv(
    category_id: Optional[int] = None,
    db: Session = Depends(get_db),
    _editor: User = Depends(require_editor_or_admin),
) -> StreamingResponse:
    stmt = select(MCQ).order_by(MCQ.category_id, desc(MCQ.created_at))
    if category_id:
        stmt = stmt.where(MCQ.category_id == category_id)
    rows = db.scalars(stmt).all()
    cats = _cat_map(db)

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "id", "category", "difficulty", "status", "question_text",
        "option_A", "option_B", "option_C", "option_D", "option_E",
        "correct_option", "explanation", "reference", "source", "source_section", "reference_detail",
    ])
    for m in rows:
        opts = m.options or {}
        writer.writerow([
            m.id,
            cats[m.category_id].name if m.category_id in cats else "",
            m.difficulty.value,
            m.status.value,
            m.question_text,
            opts.get("A", ""), opts.get("B", ""), opts.get("C", ""), opts.get("D", ""), opts.get("E", ""),
            m.correct_option,
            m.explanation,
            m.reference or "",
            m.source.name if m.source else "",
            m.source_section.name if m.source_section else "",
            m.reference_detail or "",
        ])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="rom_ortho_mcqs.csv"'},
    )


@router.get("/{mcq_id}")
def get_mcq(
    mcq_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    mcq = db.scalar(select(MCQ).where(MCQ.id == mcq_id))
    if not mcq:
        raise HTTPException(status_code=404, detail="MCQ not found.")
    if not (
        mcq.publication_status == "published"
        or (mcq.publication_status is None and mcq.status == McqStatus.PUBLISHED)
    ) and current_user.role == UserRole.READER:
        raise HTTPException(status_code=403, detail="This MCQ is not published.")
    return _serialize_mcq(mcq, _cat_map(db), _bookmarked_set(db, current_user.id))


@router.get("/{mcq_id}/versions")
def list_mcq_versions(
    mcq_id: str,
    db: Session = Depends(get_db),
    _editor: User = Depends(require_editor_or_admin),
) -> list[dict]:
    if not db.get(MCQ, mcq_id):
        raise HTTPException(status_code=404, detail="MCQ not found.")
    versions = db.scalars(
        select(MCQVersion)
        .where(MCQVersion.mcq_id == mcq_id)
        .order_by(desc(MCQVersion.version_number))
    ).all()
    return [
        {
            "id": version.id,
            "version_number": version.version_number,
            "snapshot": version.snapshot,
            "changed_by": version.changed_by,
            "created_at": version.created_at.isoformat() if version.created_at else None,
        }
        for version in versions
    ]


@router.post("/{mcq_id}/reports", status_code=201)
def report_mcq(
    mcq_id: str,
    payload: MCQReportCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    mcq = db.get(MCQ, mcq_id)
    if not mcq or not (
        mcq.publication_status == "published"
        or (mcq.publication_status is None and mcq.status == McqStatus.PUBLISHED)
    ):
        raise HTTPException(status_code=404, detail="Published MCQ not found.")
    existing = db.scalar(
        select(MCQReport.id).where(
            MCQReport.mcq_id == mcq_id,
            MCQReport.reported_by == user.id,
            MCQReport.status == "open",
        )
    )
    if existing:
        raise HTTPException(status_code=409, detail="You already have an open report for this MCQ.")
    report = MCQReport(
        mcq_id=mcq_id,
        reported_by=user.id,
        reason=payload.reason,
        details=(payload.details or "").strip() or None,
    )
    db.add(report)
    db.commit()
    db.refresh(report)
    return {"id": report.id, "status": report.status, "created_at": report.created_at.isoformat()}


@router.get("/governance/review-queue")
def list_review_queue(
    db: Session = Depends(get_db),
    _editor: User = Depends(require_editor_or_admin),
) -> list[dict]:
    items = db.scalars(
        select(MCQ)
        .where(MCQ.publication_status == "pending")
        .order_by(MCQ.submitted_at, MCQ.created_at)
        .limit(200)
    ).all()
    return [_serialize_mcq(item, _cat_map(db), set()) for item in items]


@router.post("/{mcq_id}/review")
def review_mcq(
    mcq_id: str,
    payload: MCQReviewRequest,
    db: Session = Depends(get_db),
    reviewer: User = Depends(require_editor_or_admin),
) -> dict:
    mcq = db.get(MCQ, mcq_id)
    if not mcq:
        raise HTTPException(status_code=404, detail="MCQ not found.")
    if mcq.publication_status != "pending":
        raise HTTPException(status_code=409, detail="Only pending MCQs can be reviewed.")
    if reviewer.role != UserRole.SUPER_ADMIN and mcq.created_by == reviewer.id:
        raise HTTPException(status_code=403, detail="Editors cannot review their own submissions.")
    now = utcnow()
    mcq.reviewer = reviewer.full_name
    mcq.reviewed_at = now
    mcq.publication_status = "published" if payload.approved else "draft"
    mcq.status = McqStatus.PUBLISHED if payload.approved else McqStatus.DRAFT
    mcq.published_at = now if payload.approved else None
    mcq.updated_by = reviewer.id
    _save_mcq_version(db, mcq, reviewer)
    db.commit()
    log_audit(
        db,
        action="mcq_approved" if payload.approved else "mcq_rejected",
        actor=reviewer,
        target_type="mcq",
        target_id=mcq.id,
        details={"notes": payload.notes or ""},
    )
    return _serialize_mcq(mcq, _cat_map(db), set())


@router.get("/governance/reports")
def list_mcq_reports(
    status_filter: str = Query(default="open", pattern="^(open|resolved|dismissed|all)$"),
    db: Session = Depends(get_db),
    _editor: User = Depends(require_editor_or_admin),
) -> list[dict]:
    statement = select(MCQReport).order_by(desc(MCQReport.created_at)).limit(200)
    if status_filter != "all":
        statement = statement.where(MCQReport.status == status_filter)
    rows = db.scalars(statement).all()
    return [
        {
            "id": row.id,
            "mcq_id": row.mcq_id,
            "reported_by": row.reported_by,
            "reason": row.reason,
            "details": row.details,
            "status": row.status,
            "resolution": row.resolution,
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }
        for row in rows
    ]


@router.patch("/governance/reports/{report_id}")
def resolve_mcq_report(
    report_id: str,
    payload: MCQReportResolution,
    db: Session = Depends(get_db),
    reviewer: User = Depends(require_editor_or_admin),
) -> dict:
    report = db.get(MCQReport, report_id)
    if not report:
        raise HTTPException(status_code=404, detail="MCQ report not found.")
    if report.status != "open":
        raise HTTPException(status_code=409, detail="This report is already closed.")
    report.status = payload.status
    report.resolution = payload.resolution.strip()
    report.resolved_by = reviewer.id
    report.resolved_at = utcnow()
    db.commit()
    return {"id": report.id, "status": report.status, "resolved_at": report.resolved_at.isoformat()}


@router.post("/remove-duplicates")
def remove_duplicate_mcqs(
    db: Session = Depends(get_db),
    admin: User = Depends(require_super_admin),
) -> dict:
    """Remove duplicate stems, preserving the richest record and then the earliest."""
    groups: dict[str, list[MCQ]] = {}
    rows = db.scalars(select(MCQ).order_by(MCQ.created_at, MCQ.id)).all()
    for mcq in rows:
        stem = normalize_mcq_stem(mcq.question_text)
        if stem:
            groups.setdefault(stem, []).append(mcq)

    removed = 0
    for group in groups.values():
        if len(group) < 2:
            continue

        def quality_key(mcq: MCQ) -> tuple[int, int, float, str]:
            image_count = int(bool(mcq.question_image_url)) + int(bool(mcq.explanation_image_url))
            created_at = mcq.created_at.timestamp() if mcq.created_at else float("inf")
            return (-image_count, -len(mcq.explanation or ""), created_at, mcq.id)

        keep = min(group, key=quality_key)
        for mcq in group:
            if mcq.id != keep.id:
                db.delete(mcq)
                removed += 1

    db.commit()
    log_audit(
        db,
        action="mcq_duplicates_removed",
        actor=admin,
        target_type="mcq",
        details={"removed_count": removed},
    )
    return {"removed_count": removed}


@router.post("", status_code=status.HTTP_201_CREATED)
def create_mcq(
    payload: McqCreate,
    db: Session = Depends(get_db),
    editor: User = Depends(require_editor_or_admin),
) -> dict:
    category_id, source, source_section = resolve_mcq_source(
        db, payload.source_id, payload.source_section_id, payload.category_id
    )
    cat = db.get(Category, category_id)
    if not cat:
        raise HTTPException(status_code=404, detail="Category not found.")
    if payload.topic_id is not None:
        topic = db.get(Topic, payload.topic_id)
        if not topic or topic.category_id != category_id:
            raise HTTPException(status_code=400, detail="Topic must belong to the selected subject.")
    if payload.correct_option not in payload.options:
        raise HTTPException(
            status_code=400,
            detail=f"correct_option '{payload.correct_option}' does not exist in options.",
        )
    normalized_stem = normalize_mcq_stem(payload.question_text)
    if normalized_stem and not payload.allow_duplicate:
        existing = db.execute(
            select(MCQ.id, MCQ.category_id, Category.name, MCQ.question_text)
            .join(Category, Category.id == MCQ.category_id)
            .order_by(MCQ.created_at, MCQ.id)
        )
        duplicate = next(
            (
                row
                for row in existing
                if normalize_mcq_stem(row.question_text) == normalized_stem
            ),
            None,
        )
        if duplicate:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "message": "Duplicate MCQ already exists in the Question Bank",
                    "existing_mcq": {
                        "id": duplicate.id,
                        "category_id": duplicate.category_id,
                        "category_name": duplicate.name,
                    },
                },
            )

    publication_status = (
        "pending"
        if editor.role != UserRole.SUPER_ADMIN
        else payload.publication_status
        or ("published" if payload.status == McqStatus.PUBLISHED else "draft")
    )
    now = utcnow()
    mcq = MCQ(
        category_id=category_id,
        source_id=source.id if source else None,
        source_section_id=source_section.id if source_section else None,
        reference_detail=(payload.reference_detail or "").strip() or None,
        question_text=payload.question_text.strip(),
        question_image_url=payload.question_image_url,
        explanation_image_url=payload.explanation_image_url,
        options=payload.options,
        correct_option=payload.correct_option,
        explanation=payload.explanation.strip(),
        reference=(payload.reference or "").strip() or None,
        difficulty=payload.difficulty,
        status=McqStatus.PUBLISHED if publication_status == "published" else McqStatus.DRAFT,
        tags=source_tags(payload.tags, source, source_section),
        option_a_explanation=payload.option_a_explanation,
        option_b_explanation=payload.option_b_explanation,
        option_c_explanation=payload.option_c_explanation,
        option_d_explanation=payload.option_d_explanation,
        option_e_explanation=payload.option_e_explanation,
        subtopic=(payload.subtopic or "").strip() or None,
        topic_id=payload.topic_id,
        reference_book=(payload.reference_book or "").strip() or None,
        book_edition=(payload.book_edition or "").strip() or None,
        chapter_page=(payload.chapter_page or "").strip() or None,
        exam_source=(payload.exam_source or "").strip() or None,
        exam_year=payload.exam_year,
        author=(payload.author or editor.full_name).strip() or None,
        reviewer=editor.full_name if publication_status == "published" else None,
        publication_status=publication_status,
        submitted_at=now if publication_status == "pending" else None,
        reviewed_at=now if publication_status == "published" else None,
        published_at=now if publication_status == "published" else None,
        created_by=editor.id,
        updated_by=editor.id,
    )
    db.add(mcq)
    db.flush()
    _save_mcq_version(db, mcq, editor)
    db.commit()
    db.refresh(mcq)
    log_audit(
        db,
        action="mcq_created",
        actor=editor,
        target_type="mcq",
        target_id=mcq.id,
        details={"category": cat.short_code},
    )
    return _serialize_mcq(mcq, {cat.id: cat}, set())


@router.put("/{mcq_id}")
def update_mcq(
    mcq_id: str,
    payload: McqUpdate,
    db: Session = Depends(get_db),
    editor: User = Depends(require_editor_or_admin),
) -> dict:
    mcq = db.scalar(select(MCQ).where(MCQ.id == mcq_id))
    if not mcq:
        raise HTTPException(status_code=404, detail="MCQ not found.")

    target_topic_id = (
        payload.topic_id if "topic_id" in payload.model_fields_set else mcq.topic_id
    )
    source_fields_updated = bool({"source_id", "source_section_id"} & payload.model_fields_set)
    target_source_id = payload.source_id if "source_id" in payload.model_fields_set else mcq.source_id
    if "source_section_id" in payload.model_fields_set:
        target_source_section_id = payload.source_section_id
    elif "source_id" in payload.model_fields_set and payload.source_id != mcq.source_id:
        target_source_section_id = None
    else:
        target_source_section_id = mcq.source_section_id
    if "category_id" in payload.model_fields_set:
        target_category_id = payload.category_id
    elif (
        "source_section_id" in payload.model_fields_set
        and payload.source_section_id
        and payload.source_section_id != mcq.source_section_id
    ):
        target_category_id = None
    else:
        target_category_id = mcq.category_id
    source = db.get(McqSource, target_source_id) if target_source_id else None
    source_section = (
        db.get(McqSourceSection, target_source_section_id)
        if target_source_section_id
        else None
    )
    if source_fields_updated:
        target_category_id, source, source_section = resolve_mcq_source(
            db, target_source_id, target_source_section_id, target_category_id
        )
        mcq.category_id = target_category_id
        previous_source = db.get(McqSource, mcq.source_id) if mcq.source_id else None
        previous_section = (
            db.get(McqSourceSection, mcq.source_section_id)
            if mcq.source_section_id
            else None
        )
        previous_labels = {
            label for label in (
                previous_source.name if previous_source else None,
                previous_section.name if previous_section else None,
            ) if label
        }
        mcq.tags = source_tags(
            [tag for tag in (mcq.tags or []) if tag not in previous_labels],
            source,
            source_section,
        )
        mcq.source_id = source.id if source else None
        mcq.source_section_id = source_section.id if source_section else None
    elif "category_id" in payload.model_fields_set:
        if payload.category_id is None or not db.get(Category, payload.category_id):
            raise HTTPException(status_code=404, detail="Category not found.")
        mcq.category_id = payload.category_id
    if "reference_detail" in payload.model_fields_set:
        mcq.reference_detail = (payload.reference_detail or "").strip() or None
    if target_topic_id is not None:
        topic = db.get(Topic, target_topic_id)
        target_category_id = payload.category_id or mcq.category_id
        if not topic or topic.category_id != target_category_id:
            raise HTTPException(status_code=400, detail="Topic must belong to the selected subject.")

    _save_mcq_version(db, mcq, editor)
    if payload.category_id is not None:
        if not db.scalar(select(Category).where(Category.id == payload.category_id)):
            raise HTTPException(status_code=404, detail="Category not found.")
        mcq.category_id = payload.category_id
    if payload.question_text is not None:
        mcq.question_text = payload.question_text.strip()
    if "question_image_url" in payload.model_fields_set:
        mcq.question_image_url = payload.question_image_url
    if "explanation_image_url" in payload.model_fields_set:
        mcq.explanation_image_url = payload.explanation_image_url
    for field in (
        "option_a_explanation",
        "option_b_explanation",
        "option_c_explanation",
        "option_d_explanation",
        "option_e_explanation",
        "subtopic",
        "topic_id",
        "reference_book",
        "book_edition",
        "chapter_page",
        "exam_source",
        "exam_year",
        "author",
    ):
        if field in payload.model_fields_set:
            value = getattr(payload, field)
            setattr(mcq, field, value.strip() or None if isinstance(value, str) else value)
    if payload.options is not None:
        cleaned = {k.strip().upper(): (v or "").strip() for k, v in payload.options.items() if (v or "").strip()}
        if len(cleaned) < 2:
            raise HTTPException(status_code=400, detail="At least 2 non-empty options are required.")
        mcq.options = cleaned
    if payload.correct_option is not None:
        mcq.correct_option = payload.correct_option
    if mcq.correct_option not in mcq.options:
        raise HTTPException(
            status_code=400,
            detail=f"correct_option '{mcq.correct_option}' must match one of the available options.",
        )
    if payload.explanation is not None:
        mcq.explanation = payload.explanation.strip()
    if payload.reference is not None:
        mcq.reference = payload.reference.strip() or None
    if payload.difficulty is not None:
        mcq.difficulty = payload.difficulty
    if payload.status is not None and editor.role == UserRole.SUPER_ADMIN:
        mcq.status = payload.status
    if payload.tags is not None:
        mcq.tags = payload.tags
    if editor.role == UserRole.SUPER_ADMIN:
        if payload.publication_status is not None:
            mcq.publication_status = payload.publication_status
            mcq.status = (
                McqStatus.PUBLISHED
                if payload.publication_status == "published"
                else McqStatus.DRAFT
            )
            if payload.publication_status == "published":
                mcq.published_at = utcnow()
                mcq.reviewed_at = mcq.published_at
                mcq.reviewer = editor.full_name
            else:
                mcq.published_at = None
                mcq.reviewed_at = None
                mcq.reviewer = None
    else:
        mcq.publication_status = "pending"
        mcq.status = McqStatus.DRAFT
        mcq.submitted_at = utcnow()
        mcq.reviewed_at = None
        mcq.published_at = None
        mcq.reviewer = None
    mcq.updated_by = editor.id

    db.commit()
    db.refresh(mcq)
    log_audit(db, action="mcq_updated", actor=editor, target_type="mcq", target_id=mcq.id)
    return _serialize_mcq(mcq, _cat_map(db), _bookmarked_set(db, editor.id))


@router.delete("/{mcq_id}")
def delete_mcq(
    mcq_id: str,
    db: Session = Depends(get_db),
    editor: User = Depends(require_editor_or_admin),
) -> dict:
    mcq = db.scalar(select(MCQ).where(MCQ.id == mcq_id))
    if not mcq:
        raise HTTPException(status_code=404, detail="MCQ not found.")
    db.delete(mcq)
    db.commit()
    log_audit(db, action="mcq_deleted", actor=editor, target_type="mcq", target_id=mcq_id)
    return {"deleted": True, "id": mcq_id}
