"""R3 Personal Learning Centre & Spaced Repetition API."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, select, text
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.entities import (
    Bookmark,
    Category,
    ExamAttempt,
    MCQ,
    McqStatus,
    PracticeRecord,
    User,
)
from app.models.learning import (
    UserCollection,
    UserCollectionItem,
    UserLearningPreference,
    UserMcqNote,
    UserMcqSpacedRepetition,
    UserSavedExam,
)
from app.utils.deps import get_current_user

router = APIRouter(prefix="/api/learning", tags=["learning"])


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _bind_rls_user(db: Session, user_id: str) -> None:
    try:
        db.execute(text("SELECT set_config('app.user_id', :uid, true)"), {"uid": str(user_id)})
    except Exception:
        pass


def _get_or_create_prefs(db: Session, user_id: str) -> UserLearningPreference:
    prefs = db.get(UserLearningPreference, user_id)
    if prefs is None:
        prefs = UserLearningPreference(user_id=user_id)
        db.add(prefs)
        db.commit()
        db.refresh(prefs)
    return prefs


def _serialize_mcq(mcq: MCQ, cat_map: dict[int, str], note: str = "", sr: Optional[UserMcqSpacedRepetition] = None) -> dict[str, Any]:
    return {
        "id": mcq.id,
        "category_id": mcq.category_id,
        "category_name": cat_map.get(mcq.category_id, "Orthopaedics"),
        "question_text": mcq.question_text,
        "options": mcq.options or {},
        "correct_option": mcq.correct_option,
        "explanation": mcq.explanation or "",
        "reference": getattr(mcq, "reference", None) or getattr(mcq, "reference_book", None) or "",
        "difficulty": mcq.difficulty or "medium",
        "question_image_url": getattr(mcq, "question_image_url", None),
        "explanation_image_url": getattr(mcq, "explanation_image_url", None),
        "note_text": note,
        "spaced_repetition": {
            "mastery_level": sr.mastery_level,
            "confidence": sr.confidence,
            "is_difficult": sr.is_difficult,
            "repetitions": sr.repetitions,
            "interval_days": sr.interval_days,
            "next_review_at": sr.next_review_at.isoformat() if sr.next_review_at else None,
        } if sr else None,
    }


class PreferencesIn(BaseModel):
    incorrect_interval_days: int = Field(1, ge=1, le=365)
    uncertain_interval_days: int = Field(3, ge=1, le=365)
    confident_interval_days: int = Field(7, ge=1, le=365)
    daily_goal_mcqs: int = Field(20, ge=1, le=500)


class NoteIn(BaseModel):
    note_text: str = Field("", max_length=10000)


class ReviewIn(BaseModel):
    mcq_id: str
    is_correct: bool
    confidence: str = Field("uncertain", pattern="^(incorrect|uncertain|confident)$")
    is_difficult: Optional[bool] = None


class CollectionIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=160)
    description: str = Field("", max_length=1000)
    color: str = Field("#2563eb", max_length=32)


class CollectionItemIn(BaseModel):
    mcq_id: str


class SavedExamIn(BaseModel):
    title: str = Field(..., min_length=1, max_length=160)
    exam_type: str = Field("practice", max_length=32)
    category_ids: list[int] = Field(default_factory=list)
    topic_ids: list[int] = Field(default_factory=list)
    difficulty: Optional[str] = None
    question_count: int = Field(20, ge=1, le=250)
    duration_minutes: Optional[int] = Field(None, ge=1, le=480)
    negative_marking_enabled: bool = False
    negative_marking_value: float = Field(0.25, ge=0, le=5)
    include_attempted: bool = True


@router.get("/dashboard")
def learning_dashboard(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    uid = current_user.id
    _bind_rls_user(db, uid)
    now = _utcnow()
    prefs = _get_or_create_prefs(db, uid)
    cat_map = {c.id: c.name for c in db.scalars(select(Category)).all()}

    bookmarks_count = int(db.scalar(select(func.count(Bookmark.id)).where(Bookmark.user_id == uid)) or 0)
    notes_count = int(db.scalar(select(func.count(UserMcqNote.id)).where(UserMcqNote.user_id == uid, UserMcqNote.note_text != "")) or 0)
    collections_count = int(db.scalar(select(func.count(UserCollection.id)).where(UserCollection.user_id == uid)) or 0)
    saved_exams_count = int(db.scalar(select(func.count(UserSavedExam.id)).where(UserSavedExam.user_id == uid)) or 0)
    difficult_count = int(db.scalar(select(func.count(UserMcqSpacedRepetition.id)).where(UserMcqSpacedRepetition.user_id == uid, UserMcqSpacedRepetition.is_difficult.is_(True))) or 0)
    due_count = int(db.scalar(select(func.count(UserMcqSpacedRepetition.id)).where(UserMcqSpacedRepetition.user_id == uid, UserMcqSpacedRepetition.next_review_at <= now)) or 0)
    mastered_count = int(db.scalar(select(func.count(UserMcqSpacedRepetition.id)).where(UserMcqSpacedRepetition.user_id == uid, UserMcqSpacedRepetition.mastery_level == "mastered")) or 0)

    incorrect_mcq_ids = list(dict.fromkeys(db.scalars(
        select(PracticeRecord.mcq_id)
        .where(PracticeRecord.user_id == uid, PracticeRecord.is_correct.is_(False))
        .order_by(desc(PracticeRecord.answered_at))
        .limit(100)
    ).all()))

    recent_records = db.scalars(
        select(PracticeRecord)
        .where(PracticeRecord.user_id == uid)
        .order_by(desc(PracticeRecord.answered_at))
        .limit(20)
    ).all()
    recent_ids = list(dict.fromkeys([r.mcq_id for r in recent_records]))
    recent_mcqs = {m.id: m for m in db.scalars(select(MCQ).where(MCQ.id.in_(recent_ids))).all()} if recent_ids else {}

    upcoming_sr = db.scalars(
        select(UserMcqSpacedRepetition)
        .where(UserMcqSpacedRepetition.user_id == uid)
        .order_by(UserMcqSpacedRepetition.next_review_at.asc())
        .limit(15)
    ).all()
    sr_mcqs = {m.id: m for m in db.scalars(select(MCQ).where(MCQ.id.in_([s.mcq_id for s in upcoming_sr]))).all()} if upcoming_sr else {}

    recent_exams = db.scalars(
        select(ExamAttempt)
        .where(ExamAttempt.user_id == uid)
        .order_by(desc(ExamAttempt.started_at))
        .limit(10)
    ).all()

    return {
        "counts": {
            "bookmarks": bookmarks_count,
            "incorrect": len(incorrect_mcq_ids),
            "difficult": difficult_count,
            "notes": notes_count,
            "collections": collections_count,
            "due_revision": due_count,
            "mastered": mastered_count,
            "saved_exams": saved_exams_count,
            "recent_attempted": len(recent_ids),
        },
        "preferences": {
            "incorrect_interval_days": prefs.incorrect_interval_days,
            "uncertain_interval_days": prefs.uncertain_interval_days,
            "confident_interval_days": prefs.confident_interval_days,
            "daily_goal_mcqs": prefs.daily_goal_mcqs,
        },
        "revision_schedule": [
            {
                "mcq_id": s.mcq_id,
                "question_text": sr_mcqs[s.mcq_id].question_text if s.mcq_id in sr_mcqs else "",
                "category_name": cat_map.get(sr_mcqs[s.mcq_id].category_id, "Orthopaedics") if s.mcq_id in sr_mcqs else "",
                "mastery_level": s.mastery_level,
                "confidence": s.confidence,
                "is_difficult": s.is_difficult,
                "interval_days": s.interval_days,
                "next_review_at": s.next_review_at.isoformat() if s.next_review_at else None,
                "is_due": bool(s.next_review_at and s.next_review_at <= now),
            }
            for s in upcoming_sr
            if s.mcq_id in sr_mcqs
        ],
        "recently_attempted": [
            {
                "mcq_id": r.mcq_id,
                "question_text": recent_mcqs[r.mcq_id].question_text if r.mcq_id in recent_mcqs else "",
                "category_name": cat_map.get(r.category_id, "Orthopaedics"),
                "selected_option": r.selected_option,
                "is_correct": r.is_correct,
                "answered_at": r.answered_at.isoformat() if r.answered_at else None,
            }
            for r in recent_records[:12]
            if r.mcq_id in recent_mcqs
        ],
        "learning_history": [
            {
                "id": e.id,
                "title": e.title,
                "mode": e.mode,
                "status": e.status,
                "score_percent": e.score_percent,
                "correct_count": e.correct_count,
                "total_questions": e.total_questions,
                "started_at": e.started_at.isoformat() if e.started_at else None,
                "submitted_at": e.submitted_at.isoformat() if e.submitted_at else None,
            }
            for e in recent_exams
        ],
    }


@router.put("/preferences")
def update_preferences(
    payload: PreferencesIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    uid = current_user.id
    _bind_rls_user(db, uid)
    prefs = _get_or_create_prefs(db, uid)
    prefs.incorrect_interval_days = payload.incorrect_interval_days
    prefs.uncertain_interval_days = payload.uncertain_interval_days
    prefs.confident_interval_days = payload.confident_interval_days
    prefs.daily_goal_mcqs = payload.daily_goal_mcqs
    prefs.updated_at = _utcnow()
    db.commit()
    return {
        "incorrect_interval_days": prefs.incorrect_interval_days,
        "uncertain_interval_days": prefs.uncertain_interval_days,
        "confident_interval_days": prefs.confident_interval_days,
        "daily_goal_mcqs": prefs.daily_goal_mcqs,
    }


@router.get("/items/{bucket}")
def list_bucket_mcqs(
    bucket: str,
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    uid = current_user.id
    _bind_rls_user(db, uid)
    now = _utcnow()
    cat_map = {c.id: c.name for c in db.scalars(select(Category)).all()}

    if bucket == "bookmarks":
        mcq_ids = list(db.scalars(select(Bookmark.mcq_id).where(Bookmark.user_id == uid).order_by(desc(Bookmark.created_at)).limit(limit)).all())
    elif bucket == "incorrect":
        mcq_ids = list(dict.fromkeys(db.scalars(select(PracticeRecord.mcq_id).where(PracticeRecord.user_id == uid, PracticeRecord.is_correct.is_(False)).order_by(desc(PracticeRecord.answered_at)).limit(limit * 2)).all()))[:limit]
    elif bucket == "difficult":
        mcq_ids = list(db.scalars(select(UserMcqSpacedRepetition.mcq_id).where(UserMcqSpacedRepetition.user_id == uid, UserMcqSpacedRepetition.is_difficult.is_(True)).order_by(desc(UserMcqSpacedRepetition.updated_at)).limit(limit)).all())
    elif bucket == "notes":
        mcq_ids = list(db.scalars(select(UserMcqNote.mcq_id).where(UserMcqNote.user_id == uid, UserMcqNote.note_text != "").order_by(desc(UserMcqNote.updated_at)).limit(limit)).all())
    elif bucket == "due":
        mcq_ids = list(db.scalars(select(UserMcqSpacedRepetition.mcq_id).where(UserMcqSpacedRepetition.user_id == uid, UserMcqSpacedRepetition.next_review_at <= now).order_by(UserMcqSpacedRepetition.next_review_at.asc()).limit(limit)).all())
    elif bucket == "recent":
        mcq_ids = list(dict.fromkeys(db.scalars(select(PracticeRecord.mcq_id).where(PracticeRecord.user_id == uid).order_by(desc(PracticeRecord.answered_at)).limit(limit * 2)).all()))[:limit]
    else:
        raise HTTPException(status_code=400, detail="Unsupported learning bucket")

    if not mcq_ids:
        return {"bucket": bucket, "items": []}

    mcqs_by_id = {m.id: m for m in db.scalars(select(MCQ).where(MCQ.id.in_(mcq_ids))).all()}
    notes_by_id = {n.mcq_id: n.note_text for n in db.scalars(select(UserMcqNote).where(UserMcqNote.user_id == uid, UserMcqNote.mcq_id.in_(mcq_ids))).all()}
    sr_by_id = {s.mcq_id: s for s in db.scalars(select(UserMcqSpacedRepetition).where(UserMcqSpacedRepetition.user_id == uid, UserMcqSpacedRepetition.mcq_id.in_(mcq_ids))).all()}

    items = [
        _serialize_mcq(mcqs_by_id[mid], cat_map, notes_by_id.get(mid, ""), sr_by_id.get(mid))
        for mid in mcq_ids
        if mid in mcqs_by_id
    ]
    return {"bucket": bucket, "items": items}


@router.get("/notes/{mcq_id}")
def get_mcq_note(
    mcq_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    uid = current_user.id
    _bind_rls_user(db, uid)
    note = db.scalar(select(UserMcqNote).where(UserMcqNote.user_id == uid, UserMcqNote.mcq_id == mcq_id))
    return {"mcq_id": mcq_id, "note_text": note.note_text if note else ""}


@router.put("/notes/{mcq_id}")
def upsert_mcq_note(
    mcq_id: str,
    payload: NoteIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    uid = current_user.id
    _bind_rls_user(db, uid)
    mcq = db.get(MCQ, mcq_id)
    if mcq is None:
        raise HTTPException(status_code=404, detail="MCQ not found")
    note = db.scalar(select(UserMcqNote).where(UserMcqNote.user_id == uid, UserMcqNote.mcq_id == mcq_id))
    now = _utcnow()
    if note is None:
        note = UserMcqNote(user_id=uid, mcq_id=mcq_id, note_text=payload.note_text.strip(), created_at=now, updated_at=now)
        db.add(note)
    else:
        note.note_text = payload.note_text.strip()
        note.updated_at = now
    db.commit()
    return {"mcq_id": mcq_id, "note_text": note.note_text, "updated_at": note.updated_at.isoformat()}


@router.post("/spaced-repetition/review")
def record_spaced_repetition_review(
    payload: ReviewIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    uid = current_user.id
    _bind_rls_user(db, uid)
    mcq = db.get(MCQ, payload.mcq_id)
    if mcq is None:
        raise HTTPException(status_code=404, detail="MCQ not found")

    prefs = _get_or_create_prefs(db, uid)
    now = _utcnow()
    sr = db.scalar(
        select(UserMcqSpacedRepetition).where(
            UserMcqSpacedRepetition.user_id == uid,
            UserMcqSpacedRepetition.mcq_id == payload.mcq_id,
        )
    )
    if sr is None:
        sr = UserMcqSpacedRepetition(user_id=uid, mcq_id=payload.mcq_id, created_at=now)
        db.add(sr)

    effective_conf = "incorrect" if not payload.is_correct else payload.confidence
    if effective_conf == "incorrect":
        interval = prefs.incorrect_interval_days
        sr.repetitions = 0
        sr.incorrect_count = (sr.incorrect_count or 0) + 1
        sr.mastery_level = "learning"
        sr.ease_factor = max(1.3, (sr.ease_factor or 2.5) - 0.2)
    elif effective_conf == "uncertain":
        base = prefs.uncertain_interval_days
        sr.repetitions = (sr.repetitions or 0) + 1
        sr.correct_count = (sr.correct_count or 0) + 1
        interval = base if sr.repetitions == 1 else max(base, round((sr.interval_days or base) * 1.4))
        sr.mastery_level = "reviewing"
    else:
        base = prefs.confident_interval_days
        sr.repetitions = (sr.repetitions or 0) + 1
        sr.correct_count = (sr.correct_count or 0) + 1
        interval = base if sr.repetitions == 1 else max(base, round((sr.interval_days or base) * (sr.ease_factor or 2.5)))
        sr.ease_factor = min(3.2, (sr.ease_factor or 2.5) + 0.1)
        sr.mastery_level = "mastered" if sr.repetitions >= 3 else "reviewing"

    if payload.is_difficult is not None:
        sr.is_difficult = payload.is_difficult
    elif not payload.is_correct:
        sr.is_difficult = True

    sr.confidence = effective_conf
    sr.interval_days = int(interval)
    sr.last_reviewed_at = now
    sr.next_review_at = now + timedelta(days=int(interval))
    sr.updated_at = now
    db.commit()

    return {
        "mcq_id": sr.mcq_id,
        "mastery_level": sr.mastery_level,
        "confidence": sr.confidence,
        "is_difficult": sr.is_difficult,
        "interval_days": sr.interval_days,
        "next_review_at": sr.next_review_at.isoformat(),
    }


@router.post("/difficult/{mcq_id}/toggle")
def toggle_difficult_mcq(
    mcq_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    uid = current_user.id
    _bind_rls_user(db, uid)
    mcq = db.get(MCQ, mcq_id)
    if mcq is None:
        raise HTTPException(status_code=404, detail="MCQ not found")
    now = _utcnow()
    sr = db.scalar(select(UserMcqSpacedRepetition).where(UserMcqSpacedRepetition.user_id == uid, UserMcqSpacedRepetition.mcq_id == mcq_id))
    if sr is None:
        sr = UserMcqSpacedRepetition(user_id=uid, mcq_id=mcq_id, is_difficult=True, next_review_at=now, created_at=now, updated_at=now)
        db.add(sr)
    else:
        sr.is_difficult = not sr.is_difficult
        sr.updated_at = now
    db.commit()
    return {"mcq_id": mcq_id, "is_difficult": sr.is_difficult}


@router.get("/spaced-repetition/due-session")
def start_due_revision_session(
    limit: int = Query(25, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    uid = current_user.id
    _bind_rls_user(db, uid)
    now = _utcnow()
    cat_map = {c.id: c.name for c in db.scalars(select(Category)).all()}

    due_rows = db.scalars(
        select(UserMcqSpacedRepetition)
        .where(UserMcqSpacedRepetition.user_id == uid, UserMcqSpacedRepetition.next_review_at <= now)
        .order_by(UserMcqSpacedRepetition.next_review_at.asc())
        .limit(limit)
    ).all()
    mcq_ids = [r.mcq_id for r in due_rows]

    if not mcq_ids:
        mcq_ids = list(dict.fromkeys(db.scalars(
            select(PracticeRecord.mcq_id)
            .where(PracticeRecord.user_id == uid, PracticeRecord.is_correct.is_(False))
            .order_by(desc(PracticeRecord.answered_at))
            .limit(limit)
        ).all()))

    if not mcq_ids:
        return {"items": [], "due_count": 0}

    mcqs_by_id = {m.id: m for m in db.scalars(select(MCQ).where(MCQ.id.in_(mcq_ids), MCQ.status == McqStatus.PUBLISHED)).all()}
    notes_by_id = {n.mcq_id: n.note_text for n in db.scalars(select(UserMcqNote).where(UserMcqNote.user_id == uid, UserMcqNote.mcq_id.in_(mcq_ids))).all()}
    sr_by_id = {s.mcq_id: s for s in due_rows}

    items = [
        _serialize_mcq(mcqs_by_id[mid], cat_map, notes_by_id.get(mid, ""), sr_by_id.get(mid))
        for mid in mcq_ids
        if mid in mcqs_by_id
    ]
    return {"items": items, "due_count": len(items)}


@router.get("/collections")
def list_collections(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)) -> list[dict[str, Any]]:
    uid = current_user.id
    _bind_rls_user(db, uid)
    cols = db.scalars(select(UserCollection).where(UserCollection.user_id == uid).order_by(desc(UserCollection.updated_at))).all()
    counts = dict(db.execute(select(UserCollectionItem.collection_id, func.count(UserCollectionItem.id)).where(UserCollectionItem.user_id == uid).group_by(UserCollectionItem.collection_id)).all())
    return [{"id": c.id, "name": c.name, "description": c.description, "color": c.color, "item_count": int(counts.get(c.id, 0))} for c in cols]


@router.post("/collections")
def create_collection(payload: CollectionIn, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)) -> dict[str, Any]:
    uid = current_user.id
    _bind_rls_user(db, uid)
    if db.scalar(select(UserCollection).where(UserCollection.user_id == uid, func.lower(UserCollection.name) == payload.name.strip().lower())):
        raise HTTPException(status_code=409, detail="Collection already exists")
    now = _utcnow()
    col = UserCollection(user_id=uid, name=payload.name.strip(), description=payload.description.strip(), color=payload.color, created_at=now, updated_at=now)
    db.add(col)
    db.commit()
    db.refresh(col)
    return {"id": col.id, "name": col.name, "description": col.description, "color": col.color, "item_count": 0}


@router.get("/collections/{collection_id}/items")
def get_collection_items(collection_id: str, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)) -> dict[str, Any]:
    uid = current_user.id
    _bind_rls_user(db, uid)
    col = db.scalar(select(UserCollection).where(UserCollection.id == collection_id, UserCollection.user_id == uid))
    if col is None:
        raise HTTPException(status_code=404, detail="Collection not found")
    cat_map = {c.id: c.name for c in db.scalars(select(Category)).all()}
    mcq_ids = list(db.scalars(select(UserCollectionItem.mcq_id).where(UserCollectionItem.collection_id == collection_id, UserCollectionItem.user_id == uid).order_by(desc(UserCollectionItem.added_at))).all())
    mcqs_by_id = {m.id: m for m in db.scalars(select(MCQ).where(MCQ.id.in_(mcq_ids))).all()} if mcq_ids else {}
    return {"collection": {"id": col.id, "name": col.name, "description": col.description}, "items": [_serialize_mcq(mcqs_by_id[mid], cat_map) for mid in mcq_ids if mid in mcqs_by_id]}


@router.post("/collections/{collection_id}/items")
def add_collection_item(collection_id: str, payload: CollectionItemIn, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)) -> dict[str, Any]:
    uid = current_user.id
    _bind_rls_user(db, uid)
    col = db.scalar(select(UserCollection).where(UserCollection.id == collection_id, UserCollection.user_id == uid))
    if col is None or db.get(MCQ, payload.mcq_id) is None:
        raise HTTPException(status_code=404, detail="Collection or MCQ not found")
    if db.scalar(select(UserCollectionItem).where(UserCollectionItem.collection_id == collection_id, UserCollectionItem.mcq_id == payload.mcq_id)) is None:
        db.add(UserCollectionItem(collection_id=collection_id, user_id=uid, mcq_id=payload.mcq_id, added_at=_utcnow()))
        col.updated_at = _utcnow()
        db.commit()
    return {"collection_id": collection_id, "mcq_id": payload.mcq_id, "added": True}


@router.delete("/collections/{collection_id}")
def delete_collection(collection_id: str, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)) -> dict[str, Any]:
    uid = current_user.id
    _bind_rls_user(db, uid)
    col = db.scalar(select(UserCollection).where(UserCollection.id == collection_id, UserCollection.user_id == uid))
    if col is None:
        raise HTTPException(status_code=404, detail="Collection not found")
    db.delete(col)
    db.commit()
    return {"deleted": True}


@router.get("/saved-exams")
def list_saved_exams(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)) -> list[dict[str, Any]]:
    uid = current_user.id
    _bind_rls_user(db, uid)
    rows = db.scalars(select(UserSavedExam).where(UserSavedExam.user_id == uid).order_by(desc(UserSavedExam.created_at))).all()
    return [{"id": r.id, "title": r.title, "exam_type": r.exam_type, "category_ids": r.category_ids or [], "topic_ids": r.topic_ids or [], "difficulty": r.difficulty, "question_count": r.question_count, "duration_minutes": r.duration_minutes, "negative_marking_enabled": r.negative_marking_enabled, "negative_marking_value": r.negative_marking_value, "include_attempted": r.include_attempted} for r in rows]


@router.post("/saved-exams")
def create_saved_exam(payload: SavedExamIn, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)) -> dict[str, Any]:
    uid = current_user.id
    _bind_rls_user(db, uid)
    now = _utcnow()
    row = UserSavedExam(user_id=uid, title=payload.title.strip(), exam_type=payload.exam_type, category_ids=payload.category_ids, topic_ids=payload.topic_ids, difficulty=payload.difficulty, question_count=payload.question_count, duration_minutes=payload.duration_minutes, negative_marking_enabled=payload.negative_marking_enabled, negative_marking_value=payload.negative_marking_value, include_attempted=payload.include_attempted, created_at=now, updated_at=now)
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "title": row.title}


@router.delete("/saved-exams/{saved_exam_id}")
def delete_saved_exam(saved_exam_id: str, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)) -> dict[str, Any]:
    uid = current_user.id
    _bind_rls_user(db, uid)
    row = db.scalar(select(UserSavedExam).where(UserSavedExam.id == saved_exam_id, UserSavedExam.user_id == uid))
    if row is None:
        raise HTTPException(status_code=404, detail="Saved exam not found")
    db.delete(row)
    db.commit()
    return {"deleted": True}
