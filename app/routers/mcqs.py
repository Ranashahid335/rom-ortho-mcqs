"""MCQ Bank, Practice Mode, Bookmarks, and Editor/Admin CRUD endpoints."""

from __future__ import annotations

import csv
import io
from typing import Optional

import httpx
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy import desc, func, or_, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.database import get_db
from app.models.entities import (
    Bookmark,
    Category,
    DifficultyLevel,
    MCQ,
    McqStatus,
    PracticeRecord,
    User,
    UserRole,
)
from app.schemas.dto import McqCreate, McqUpdate, PracticeAnswerRequest
from app.services.image_storage import upload_image_to_supabase
from app.utils.audit import log_audit
from app.utils.deps import get_current_user, require_editor_or_admin, require_super_admin
from app.utils.text_normalize import normalize_mcq_stem

router = APIRouter(prefix="/api/mcqs", tags=["mcqs"])


def _serialize_mcq(
    mcq: MCQ,
    cat_map: dict[int, Category],
    bookmarked_ids: set[str],
    include_answer: bool = True,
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
        "is_bookmarked": mcq.id in bookmarked_ids,
        "created_at": mcq.created_at.isoformat() if mcq.created_at else None,
        "updated_at": mcq.updated_at.isoformat() if mcq.updated_at else None,
    }
    if include_answer:
        data["correct_option"] = mcq.correct_option
        data["explanation"] = mcq.explanation
    return data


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
        stmt = stmt.where(MCQ.status == McqStatus.PUBLISHED)
    elif status_filter:
        stmt = stmt.where(MCQ.status == status_filter)

    if category_id:
        stmt = stmt.where(MCQ.category_id == category_id)
    if difficulty:
        stmt = stmt.where(MCQ.difficulty == difficulty)
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                MCQ.question_text.ilike(pattern),
                MCQ.explanation.ilike(pattern),
                MCQ.reference.ilike(pattern),
            )
        )
    if bookmarked_only:
        if not bookmarked_ids:
            return {"items": [], "total": 0, "page": page, "page_size": page_size, "pages": 0}
        stmt = stmt.where(MCQ.id.in_(bookmarked_ids))

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(
        stmt.order_by(desc(MCQ.created_at))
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
    difficulty: Optional[DifficultyLevel] = None,
    count: int = Query(default=15, ge=1, le=100),
    mode: str = Query(default="all", pattern="^(all|bookmarked|incorrect)$"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Fetch randomized published MCQs for interactive Practice Mode."""
    bookmarked_ids = _bookmarked_set(db, current_user.id)
    stmt = select(MCQ).where(MCQ.status == McqStatus.PUBLISHED)

    if category_ids:
        try:
            ids = [int(x.strip()) for x in category_ids.split(",") if x.strip()]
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
        sub = (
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

    # PostgreSQL RANDOM() ordering
    rows = db.scalars(stmt.order_by(func.random()).limit(count)).all()
    cats = _cat_map(db)
    return {
        "items": [_serialize_mcq(m, cats, bookmarked_ids, include_answer=True) for m in rows],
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
        "correct_option", "explanation", "reference",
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
    if mcq.status != McqStatus.PUBLISHED and current_user.role == UserRole.READER:
        raise HTTPException(status_code=403, detail="This MCQ is not published.")
    return _serialize_mcq(mcq, _cat_map(db), _bookmarked_set(db, current_user.id))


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
    cat = db.scalar(select(Category).where(Category.id == payload.category_id))
    if not cat:
        raise HTTPException(status_code=404, detail="Category not found.")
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

    mcq = MCQ(
        category_id=payload.category_id,
        question_text=payload.question_text.strip(),
        question_image_url=payload.question_image_url,
        explanation_image_url=payload.explanation_image_url,
        options=payload.options,
        correct_option=payload.correct_option,
        explanation=payload.explanation.strip(),
        reference=(payload.reference or "").strip() or None,
        difficulty=payload.difficulty,
        status=payload.status,
        tags=payload.tags or [],
        created_by=editor.id,
        updated_by=editor.id,
    )
    db.add(mcq)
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
    if payload.status is not None:
        mcq.status = payload.status
    if payload.tags is not None:
        mcq.tags = payload.tags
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
