"""Mock Exam & Timed Assessment engine backed by PostgreSQL."""

from __future__ import annotations

import random
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.entities import (
    Category,
    ExamAnswer,
    ExamAttempt,
    MCQ,
    McqStatus,
    User,
)
from app.schemas.dto import ExamSaveAnswerRequest, ExamStartRequest, ExamSubmitRequest
from app.utils.deps import get_current_user

router = APIRouter(prefix="/api/exams", tags=["exams"])


def _cat_map(db: Session) -> dict[int, Category]:
    return {c.id: c for c in db.scalars(select(Category)).all()}


def _build_balanced_questions(db: Session, payload: ExamStartRequest) -> list[MCQ]:
    """Select MCQs balanced across selected categories (or all 15 categories)."""
    stmt = select(MCQ).where(MCQ.status == McqStatus.PUBLISHED)
    if payload.category_ids:
        stmt = stmt.where(MCQ.category_id.in_(payload.category_ids))
    if payload.difficulty:
        stmt = stmt.where(MCQ.difficulty == payload.difficulty)

    pool = list(db.scalars(stmt).all())
    if not pool:
        raise HTTPException(
            status_code=400,
            detail="No published MCQs match your selected filters.",
        )

    target = min(payload.question_count, len(pool))
    # Group by category for balanced mock distribution
    by_cat: dict[int, list[MCQ]] = {}
    for m in pool:
        by_cat.setdefault(m.category_id, []).append(m)
    for items in by_cat.values():
        random.shuffle(items)

    cat_keys = list(by_cat.keys())
    random.shuffle(cat_keys)

    selected: list[MCQ] = []
    while len(selected) < target:
        added_any = False
        for ck in cat_keys:
            if by_cat[ck] and len(selected) < target:
                selected.append(by_cat[ck].pop())
                added_any = True
        if not added_any:
            break

    random.shuffle(selected)
    return selected


def _serialize_exam_question(mcq: MCQ, cat_map: dict[int, Category], ans: ExamAnswer | None) -> dict:
    cat = cat_map.get(mcq.category_id)
    return {
        "id": mcq.id,
        "category_id": mcq.category_id,
        "category_name": cat.name if cat else "Unknown",
        "category_code": cat.short_code if cat else "ORT",
        "question_text": mcq.question_text,
        "question_image_url": mcq.question_image_url,
        "explanation_image_url": mcq.explanation_image_url,
        "options": mcq.options,
        "difficulty": mcq.difficulty.value,
        "selected_option": ans.selected_option if ans else None,
        "is_flagged": ans.is_flagged if ans else False,
    }


@router.post("/start", status_code=status.HTTP_201_CREATED)
def start_exam(
    payload: ExamStartRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    mcqs = _build_balanced_questions(db, payload)
    q_ids = [m.id for m in mcqs]

    default_title = (
        "Full Ortho Mock Exam"
        if not payload.category_ids
        else f"Focused Mock ({len(payload.category_ids)} Categories)"
    )
    attempt = ExamAttempt(
        user_id=current_user.id,
        mode=payload.mode,
        title=(payload.title or default_title).strip(),
        category_ids=payload.category_ids or [],
        question_ids=q_ids,
        total_questions=len(q_ids),
        duration_minutes=payload.duration_minutes,
        status="in_progress",
    )
    db.add(attempt)
    db.flush()

    for m in mcqs:
        db.add(ExamAnswer(attempt_id=attempt.id, mcq_id=m.id, selected_option=None, is_correct=False, is_flagged=False))

    db.commit()
    db.refresh(attempt)

    cats = _cat_map(db)
    return {
        "attempt_id": attempt.id,
        "title": attempt.title,
        "mode": attempt.mode,
        "total_questions": attempt.total_questions,
        "duration_minutes": attempt.duration_minutes,
        "status": attempt.status,
        "started_at": attempt.started_at.isoformat(),
        "questions": [_serialize_exam_question(m, cats, None) for m in mcqs],
    }


@router.get("/history")
def exam_history(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[dict]:
    attempts = db.scalars(
        select(ExamAttempt)
        .where(ExamAttempt.user_id == current_user.id)
        .order_by(desc(ExamAttempt.started_at))
        .limit(50)
    ).all()
    return [
        {
            "id": a.id,
            "title": a.title,
            "mode": a.mode,
            "total_questions": a.total_questions,
            "answered_count": a.answered_count,
            "correct_count": a.correct_count,
            "score_percent": a.score_percent,
            "duration_minutes": a.duration_minutes,
            "time_spent_seconds": a.time_spent_seconds,
            "status": a.status,
            "started_at": a.started_at.isoformat() if a.started_at else None,
            "submitted_at": a.submitted_at.isoformat() if a.submitted_at else None,
        }
        for a in attempts
    ]


@router.get("/{attempt_id}")
def get_exam_attempt(
    attempt_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    attempt = db.scalar(
        select(ExamAttempt).where(
            ExamAttempt.id == attempt_id,
            ExamAttempt.user_id == current_user.id,
        )
    )
    if not attempt:
        raise HTTPException(status_code=404, detail="Exam attempt not found.")

    answers = {
        a.mcq_id: a
        for a in db.scalars(select(ExamAnswer).where(ExamAnswer.attempt_id == attempt.id)).all()
    }
    mcqs_by_id = {
        m.id: m
        for m in db.scalars(select(MCQ).where(MCQ.id.in_(attempt.question_ids or []))).all()
    }
    cats = _cat_map(db)

    if attempt.status == "completed":
        return _build_result_payload(attempt, mcqs_by_id, answers, cats)

    ordered_questions = [
        _serialize_exam_question(mcqs_by_id[qid], cats, answers.get(qid))
        for qid in (attempt.question_ids or [])
        if qid in mcqs_by_id
    ]
    return {
        "attempt_id": attempt.id,
        "title": attempt.title,
        "mode": attempt.mode,
        "total_questions": attempt.total_questions,
        "duration_minutes": attempt.duration_minutes,
        "status": attempt.status,
        "started_at": attempt.started_at.isoformat(),
        "questions": ordered_questions,
    }


@router.patch("/{attempt_id}/answer")
def save_exam_answer(
    attempt_id: str,
    payload: ExamSaveAnswerRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    attempt = db.scalar(
        select(ExamAttempt).where(
            ExamAttempt.id == attempt_id,
            ExamAttempt.user_id == current_user.id,
        )
    )
    if not attempt:
        raise HTTPException(status_code=404, detail="Exam attempt not found.")
    if attempt.status == "completed":
        raise HTTPException(status_code=400, detail="This exam has already been submitted.")

    ans = db.scalar(
        select(ExamAnswer).where(
            ExamAnswer.attempt_id == attempt.id,
            ExamAnswer.mcq_id == payload.mcq_id,
        )
    )
    if not ans:
        raise HTTPException(status_code=404, detail="Question not part of this exam.")

    if payload.selected_option is not None:
        cleaned = payload.selected_option.strip().upper()
        ans.selected_option = cleaned if cleaned else None
        ans.answered_at = datetime.now(timezone.utc)
    if payload.is_flagged is not None:
        ans.is_flagged = payload.is_flagged

    db.commit()
    return {
        "attempt_id": attempt.id,
        "mcq_id": ans.mcq_id,
        "selected_option": ans.selected_option,
        "is_flagged": ans.is_flagged,
    }


def _build_result_payload(
    attempt: ExamAttempt,
    mcqs_by_id: dict[str, MCQ],
    answers: dict[str, ExamAnswer],
    cats: dict[int, Category],
) -> dict:
    category_breakdown: dict[int, dict] = {}
    review_items = []

    for qid in attempt.question_ids or []:
        m = mcqs_by_id.get(qid)
        if not m:
            continue
        ans = answers.get(qid)
        cat = cats.get(m.category_id)
        selected = ans.selected_option if ans else None
        is_correct = bool(selected and selected.upper() == m.correct_option.upper())

        cb = category_breakdown.setdefault(
            m.category_id,
            {
                "category_id": m.category_id,
                "category_name": cat.name if cat else "Unknown",
                "short_code": cat.short_code if cat else "ORT",
                "total": 0,
                "correct": 0,
                "accuracy_percent": 0,
            },
        )
        cb["total"] += 1
        if is_correct:
            cb["correct"] += 1

        review_items.append(
            {
                "mcq_id": m.id,
                "category_id": m.category_id,
                "category_name": cat.name if cat else "Unknown",
                "category_code": cat.short_code if cat else "ORT",
                "question_text": m.question_text,
                "question_image_url": m.question_image_url,
                "explanation_image_url": m.explanation_image_url,
                "options": m.options,
                "selected_option": selected,
                "correct_option": m.correct_option,
                "is_correct": is_correct,
                "is_flagged": ans.is_flagged if ans else False,
                "explanation": m.explanation,
                "reference": m.reference,
                "difficulty": m.difficulty.value,
            }
        )

    breakdown_list = []
    for cb in category_breakdown.values():
        cb["accuracy_percent"] = round((cb["correct"] / cb["total"]) * 100) if cb["total"] else 0
        breakdown_list.append(cb)
    breakdown_list.sort(key=lambda x: x["accuracy_percent"])

    return {
        "attempt_id": attempt.id,
        "title": attempt.title,
        "mode": attempt.mode,
        "status": attempt.status,
        "total_questions": attempt.total_questions,
        "answered_count": attempt.answered_count,
        "correct_count": attempt.correct_count,
        "score_percent": attempt.score_percent,
        "passed": attempt.score_percent >= 60,
        "duration_minutes": attempt.duration_minutes,
        "time_spent_seconds": attempt.time_spent_seconds,
        "started_at": attempt.started_at.isoformat() if attempt.started_at else None,
        "submitted_at": attempt.submitted_at.isoformat() if attempt.submitted_at else None,
        "category_breakdown": breakdown_list,
        "review": review_items,
    }


@router.post("/{attempt_id}/submit")
def submit_exam(
    attempt_id: str,
    payload: ExamSubmitRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    attempt = db.scalar(
        select(ExamAttempt).where(
            ExamAttempt.id == attempt_id,
            ExamAttempt.user_id == current_user.id,
        )
    )
    if not attempt:
        raise HTTPException(status_code=404, detail="Exam attempt not found.")

    answers = {
        a.mcq_id: a
        for a in db.scalars(select(ExamAnswer).where(ExamAnswer.attempt_id == attempt.id)).all()
    }
    mcqs_by_id = {
        m.id: m
        for m in db.scalars(select(MCQ).where(MCQ.id.in_(attempt.question_ids or []))).all()
    }
    cats = _cat_map(db)

    if attempt.status != "completed":
        answered = 0
        correct = 0
        for qid, m in mcqs_by_id.items():
            ans = answers.get(qid)
            if ans and ans.selected_option:
                answered += 1
                is_ok = ans.selected_option.upper() == m.correct_option.upper()
                ans.is_correct = is_ok
                if is_ok:
                    correct += 1
        total = len(attempt.question_ids or [])
        attempt.answered_count = answered
        attempt.correct_count = correct
        attempt.score_percent = round((correct / total) * 100) if total else 0
        attempt.time_spent_seconds = payload.time_spent_seconds
        attempt.status = "completed"
        attempt.submitted_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(attempt)

    return _build_result_payload(attempt, mcqs_by_id, answers, cats)
