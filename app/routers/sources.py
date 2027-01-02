"""Source and source sub-section catalog with per-user practice summaries."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.entities import (
    ExamAnswer,
    ExamAttempt,
    MCQ,
    McqSource,
    McqSourceSection,
    McqStatus,
    PracticeRecord,
    User,
    UserRole,
)
from app.utils.deps import get_current_user, require_roles

router = APIRouter(prefix="/api/sources", tags=["sources"])
require_super_admin = require_roles(UserRole.SUPER_ADMIN)


class SourceCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=160)
    code: Optional[str] = Field(default=None, max_length=40)
    description: Optional[str] = None


class SourceUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=160)
    code: Optional[str] = Field(default=None, max_length=40)
    description: Optional[str] = None
    is_active: Optional[bool] = None


class SectionCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=160)
    sort_order: int = Field(default=0, ge=0)


class SectionUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=160)
    sort_order: Optional[int] = Field(default=None, ge=0)
    is_active: Optional[bool] = None


def _published_filter():
    return or_(
        MCQ.publication_status == "published",
        (MCQ.publication_status.is_(None)) & (MCQ.status == McqStatus.PUBLISHED),
    )


def _source_payload(source: McqSource, stats: dict[str, dict[str, int | float]]) -> dict:
    source_stats = stats.get(source.id, {})
    sections = []
    for section in sorted(source.sections, key=lambda row: (row.sort_order, row.name.casefold())):
        section_stats = stats.get(section.id, {})
        sections.append({
            "id": section.id,
            "source_id": section.source_id,
            "name": section.name,
            "sort_order": section.sort_order,
            "is_active": section.is_active,
            "total_mcqs": section_stats.get("total_mcqs", 0),
            "practiced_count": section_stats.get("practiced_count", 0),
            "accuracy_percent": section_stats.get("accuracy_percent", 0.0),
        })
    return {
        "id": source.id,
        "name": source.name,
        "code": source.code,
        "description": source.description,
        "is_active": source.is_active,
        "created_at": source.created_at.isoformat() if source.created_at else None,
        "total_mcqs": source_stats.get("total_mcqs", 0),
        "practiced_count": source_stats.get("practiced_count", 0),
        "accuracy_percent": source_stats.get("accuracy_percent", 0.0),
        "sections": [section for section in sections if section["is_active"]],
    }


def _practice_stats(db: Session, user_id: str, sources: list[McqSource]) -> dict[str, dict[str, int | float]]:
    source_ids = [source.id for source in sources]
    if not source_ids:
        return {}
    published_mcqs = db.scalars(
        select(MCQ).where(
            _published_filter(),
            MCQ.source_id.in_(source_ids),
        )
    ).all()
    stats: dict[str, dict[str, int | float]] = {}
    mcq_map = {mcq.id: mcq for mcq in published_mcqs}
    for mcq in published_mcqs:
        for key in (mcq.source_id, mcq.source_section_id):
            if key:
                stats.setdefault(key, {"total_mcqs": 0, "practiced_count": 0, "accuracy_percent": 0.0})
                stats[key]["total_mcqs"] += 1

    if mcq_map:
        attempt_rows = [
            (str(mcq_id), bool(is_correct), answered_at)
            for mcq_id, is_correct, answered_at in db.execute(
                select(PracticeRecord.mcq_id, PracticeRecord.is_correct, PracticeRecord.answered_at)
                .where(PracticeRecord.user_id == user_id, PracticeRecord.mcq_id.in_(mcq_map))
            ).all()
        ]
        attempt_rows.extend(
            (str(mcq_id), bool(is_correct), answered_at)
            for mcq_id, is_correct, answered_at in db.execute(
                select(ExamAnswer.mcq_id, ExamAnswer.is_correct, ExamAnswer.answered_at)
                .join(ExamAttempt, ExamAttempt.id == ExamAnswer.attempt_id)
                .where(
                    ExamAttempt.user_id == user_id,
                    ExamAnswer.mcq_id.in_(mcq_map),
                    ExamAnswer.selected_option.is_not(None),
                )
            ).all()
        )
        attempt_rows.sort(
            key=lambda row: (
                row[2].replace(tzinfo=timezone.utc)
                if isinstance(row[2], datetime) and row[2].tzinfo is None
                else row[2] or datetime.min.replace(tzinfo=timezone.utc)
            )
        )
        first_attempts: dict[str, bool] = {}
        for mcq_id, is_correct, _answered_at in attempt_rows:
            first_attempts.setdefault(mcq_id, is_correct)
        correct_counts: dict[str, int] = {}
        for mcq_id, is_correct in first_attempts.items():
            mcq = mcq_map[mcq_id]
            for key in (mcq.source_id, mcq.source_section_id):
                if key:
                    stats[key]["practiced_count"] += 1
                    correct_counts[key] = correct_counts.get(key, 0) + int(is_correct)
        for key, correct in correct_counts.items():
            practiced = int(stats[key]["practiced_count"])
            stats[key]["accuracy_percent"] = round(correct * 100 / practiced, 1) if practiced else 0.0
    return stats


def _commit_or_conflict(db: Session, message: str) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=message) from exc


@router.get("")
def list_sources(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[dict]:
    sources = db.scalars(
        select(McqSource)
        .where(McqSource.is_active.is_(True))
        .order_by(func.lower(McqSource.name))
    ).all()
    stats = _practice_stats(db, str(user.id), sources)
    return [_source_payload(source, stats) for source in sources]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_source(
    payload: SourceCreate,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_super_admin),
) -> dict:
    source = McqSource(
        name=payload.name.strip(),
        code=payload.code.strip() if payload.code else None,
        description=payload.description.strip() if payload.description else None,
    )
    db.add(source)
    _commit_or_conflict(db, "A source with this name already exists.")
    db.refresh(source)
    return _source_payload(source, {})


@router.patch("/{source_id}")
def update_source(
    source_id: str,
    payload: SourceUpdate,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_super_admin),
) -> dict:
    source = db.get(McqSource, source_id)
    if not source:
        raise HTTPException(status_code=404, detail="Source not found.")
    for field in payload.model_fields_set:
        value = getattr(payload, field)
        setattr(source, field, value.strip() if isinstance(value, str) else value)
    _commit_or_conflict(db, "A source with this name already exists.")
    db.refresh(source)
    return _source_payload(source, {})


@router.delete("/{source_id}")
def delete_source(
    source_id: str,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_super_admin),
) -> dict:
    source = db.get(McqSource, source_id)
    if not source:
        raise HTTPException(status_code=404, detail="Source not found.")
    db.delete(source)
    db.commit()
    return {"deleted": True, "id": source_id}


@router.post("/{source_id}/sections", status_code=status.HTTP_201_CREATED)
def create_section(
    source_id: str,
    payload: SectionCreate,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_super_admin),
) -> dict:
    source = db.get(McqSource, source_id)
    if not source:
        raise HTTPException(status_code=404, detail="Source not found.")
    section = McqSourceSection(
        source_id=source_id,
        name=payload.name.strip(),
        sort_order=payload.sort_order,
    )
    db.add(section)
    _commit_or_conflict(db, "A sub-section with this name already exists for the source.")
    db.refresh(section)
    return {
        "id": section.id,
        "source_id": section.source_id,
        "name": section.name,
        "sort_order": section.sort_order,
        "is_active": section.is_active,
    }


@router.patch("/sections/{section_id}")
def update_section(
    section_id: str,
    payload: SectionUpdate,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_super_admin),
) -> dict:
    section = db.get(McqSourceSection, section_id)
    if not section:
        raise HTTPException(status_code=404, detail="Source sub-section not found.")
    for field in ("name", "sort_order", "is_active"):
        if field in payload.model_fields_set:
            value = getattr(payload, field)
            setattr(section, field, value.strip() if isinstance(value, str) else value)
    _commit_or_conflict(db, "A sub-section with this name already exists for the source.")
    db.refresh(section)
    return {
        "id": section.id,
        "source_id": section.source_id,
        "name": section.name,
        "sort_order": section.sort_order,
        "is_active": section.is_active,
    }


@router.delete("/sections/{section_id}")
def delete_section(
    section_id: str,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_super_admin),
) -> dict:
    section = db.get(McqSourceSection, section_id)
    if not section:
        raise HTTPException(status_code=404, detail="Source sub-section not found.")
    db.delete(section)
    db.commit()
    return {"deleted": True, "id": section_id}
