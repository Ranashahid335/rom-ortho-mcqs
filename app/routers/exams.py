"""Professional examination engine backed by isolated attempt snapshots."""

from __future__ import annotations

import random
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.entities import (
    Bookmark,
    Category,
    ExamAnswer,
    ExamAttempt,
    MCQ,
    McqStatus,
    PracticeRecord,
    User,
)
from app.schemas.dto import ExamSaveAnswerRequest, ExamStartRequest, ExamSubmitRequest
from app.utils.deps import get_current_user

router = APIRouter(prefix="/api/exams", tags=["exams"])

EXAM_TYPES = {
    "practice",
    "timed",
    "full_mock",
    "subject",
    "topic",
    "incorrect",
    "bookmarked",
    "random",
    "image_based",
    "clinical_case",
}


def _cat_map(db: Session) -> dict[int, Category]:
    return {c.id: c for c in db.scalars(select(Category)).all()}


def _tags(mcq: MCQ) -> list[str]:
    tags = mcq.tags or []
    return [str(tag).strip() for tag in tags if str(tag).strip()] if isinstance(tags, list) else []


def _snapshot(mcq: MCQ, cat: Category | None) -> dict[str, Any]:
    return {
        "question_text": mcq.question_text,
        "category_id": mcq.category_id,
        "category_name": cat.name if cat else "Unknown",
        "category_code": cat.short_code if cat else "ORT",
        "tags": _tags(mcq),
        "options": mcq.options or {},
        "correct_option": mcq.correct_option,
        "explanation": mcq.explanation or "",
        "reference": mcq.reference,
        "option_explanations": {
            "A": mcq.option_a_explanation,
            "B": mcq.option_b_explanation,
            "C": mcq.option_c_explanation,
            "D": mcq.option_d_explanation,
            "E": mcq.option_e_explanation,
        },
        "topic_id": mcq.topic_id,
        "topic_name": mcq.topic.name if mcq.topic else None,
        "subtopic": mcq.subtopic,
        "reference_book": mcq.reference_book,
        "book_edition": mcq.book_edition,
        "chapter_page": mcq.chapter_page,
        "exam_source": mcq.exam_source,
        "exam_year": mcq.exam_year,
        "difficulty": mcq.difficulty.value,
        "question_image_url": mcq.question_image_url,
        "explanation_image_url": mcq.explanation_image_url,
    }


def _serialize_question(
    mcq: MCQ | None,
    snapshot: dict[str, Any],
    answer: ExamAnswer,
) -> dict:
    data = {
        "id": answer.mcq_id,
        "category_id": snapshot.get("category_id", mcq.category_id if mcq else None),
        "category_name": snapshot.get("category_name", "Unknown"),
        "category_code": snapshot.get("category_code", "ORT"),
        "topic_tags": snapshot.get("tags", []),
        "question_text": snapshot.get("question_text", ""),
        "question_image_url": snapshot.get("question_image_url"),
        "options": snapshot.get("options", {}),
        "option_order": answer.option_order or list((snapshot.get("options") or {}).keys()),
        "difficulty": snapshot.get("difficulty", "medium"),
        "selected_option": answer.selected_option,
        "is_flagged": answer.is_flagged,
    }
    return data


def _load_attempt_rows(
    db: Session, attempt: ExamAttempt
) -> tuple[dict[str, ExamAnswer], dict[str, MCQ], dict[int, Category]]:
    answers = {
        answer.mcq_id: answer
        for answer in db.scalars(
            select(ExamAnswer).where(ExamAnswer.attempt_id == attempt.id)
        ).all()
    }
    mcqs = {
        mcq.id: mcq
        for mcq in db.scalars(
            select(MCQ).where(MCQ.id.in_(attempt.question_ids or []))
        ).all()
    }
    return answers, mcqs, _cat_map(db)


def _attempt_expired(attempt: ExamAttempt, now: datetime | None = None) -> bool:
    if attempt.status != "in_progress" or not attempt.duration_minutes:
        return False
    now = now or datetime.now(timezone.utc)
    started = attempt.started_at
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    return (now - started).total_seconds() >= attempt.duration_minutes * 60


def _make_result(
    attempt: ExamAttempt,
    answers: dict[str, ExamAnswer],
    mcqs: dict[str, MCQ],
) -> dict:
    subject_stats: dict[str, dict] = {}
    topic_stats: dict[str, dict] = {}
    review: list[dict] = []
    correct = incorrect = answered = 0

    for index, mcq_id in enumerate(attempt.question_ids or [], start=1):
        answer = answers.get(mcq_id)
        if not answer:
            continue
        snapshot = answer.question_snapshot or {}
        mcq = mcqs.get(mcq_id)
        if not snapshot and mcq:
            snapshot = _snapshot(mcq, None)
        if not snapshot:
            continue

        selected = answer.selected_option
        correct_option = snapshot.get("correct_option", mcq.correct_option if mcq else None)
        is_correct = bool(selected and correct_option and selected == correct_option)
        if selected:
            answered += 1
            if is_correct:
                correct += 1
            else:
                incorrect += 1

        category_id = snapshot.get("category_id", mcq.category_id if mcq else 0)
        subject_name = snapshot.get("category_name", "Unknown")
        subject_key = str(category_id)
        subject = subject_stats.setdefault(
            subject_key,
            {
                "category_id": category_id,
                "name": subject_name,
                "short_code": snapshot.get("category_code", "ORT"),
                "total": 0,
                "correct": 0,
            },
        )
        subject["total"] += 1
        subject["correct"] += int(is_correct)

        tags = snapshot.get("tags") or []
        topic_labels = list(tags) if isinstance(tags, list) else []
        topic_labels.extend((snapshot.get("topic_name"), snapshot.get("subtopic")))
        for tag in dict.fromkeys(topic_labels):
            label = str(tag or "").strip()
            if label:
                topic = topic_stats.setdefault(
                    label, {"topic": label, "total": 0, "correct": 0}
                )
                topic["total"] += 1
                topic["correct"] += int(is_correct)

        options = snapshot.get("options") or (mcq.options if mcq else {})
        review.append(
            {
                "mcq_id": mcq_id,
                "number": index,
                "category_id": category_id,
                "category_name": subject_name,
                "category_code": snapshot.get("category_code", "ORT"),
                "topic_tags": tags,
                "question_text": snapshot.get("question_text", ""),
                "question_image_url": snapshot.get("question_image_url"),
                "explanation_image_url": snapshot.get("explanation_image_url"),
                "options": options,
                "option_order": answer.option_order or list(options.keys()),
                "selected_option": selected,
                "correct_option": correct_option,
                "is_correct": is_correct,
                "is_flagged": answer.is_flagged,
                "explanation": snapshot.get("explanation", ""),
                "reference": snapshot.get("reference"),
                "option_explanations": snapshot.get("option_explanations") or {},
                "topic_name": snapshot.get("topic_name"),
                "subtopic": snapshot.get("subtopic"),
                "difficulty": snapshot.get("difficulty", "medium"),
                "awarded_points": answer.awarded_points,
            }
        )

    for group in (subject_stats, topic_stats):
        for stats in group.values():
            stats["accuracy_percent"] = (
                round(stats["correct"] * 100 / stats["total"]) if stats["total"] else 0
            )

    total = attempt.total_questions
    return {
        "attempt_id": attempt.id,
        "title": attempt.title,
        "mode": attempt.mode,
        "exam_type": attempt.exam_type,
        "status": attempt.status,
        "total_questions": total,
        "answered_count": answered,
        "correct_count": correct,
        "incorrect_count": incorrect,
        "unattempted_count": max(total - answered, 0),
        "total_score": round(attempt.total_score, 2),
        "score_percent": attempt.score_percent,
        "passed": attempt.score_percent >= 60,
        "negative_marking_enabled": attempt.negative_marking_enabled,
        "negative_marking_value": attempt.negative_marking_value,
        "duration_minutes": attempt.duration_minutes,
        "time_spent_seconds": attempt.time_spent_seconds,
        "average_time_per_question_seconds": (
            round(attempt.time_spent_seconds / total, 1) if total else 0
        ),
        "started_at": attempt.started_at.isoformat() if attempt.started_at else None,
        "submitted_at": attempt.submitted_at.isoformat() if attempt.submitted_at else None,
        "subject_breakdown": sorted(subject_stats.values(), key=lambda row: row["name"]),
        "topic_breakdown": sorted(topic_stats.values(), key=lambda row: row["topic"].lower()),
        "category_breakdown": [
            {
                **row,
                "short_code": next(
                    (item["category_code"] for item in review if item["category_id"] == row["category_id"]),
                    "ORT",
                ),
            }
            for row in sorted(subject_stats.values(), key=lambda item: item["accuracy_percent"])
        ],
        "review": review,
    }


def _complete_attempt(
    db: Session,
    attempt: ExamAttempt,
    answers: dict[str, ExamAnswer],
    mcqs: dict[str, MCQ],
    *,
    now: datetime | None = None,
) -> None:
    if attempt.status == "completed":
        return
    now = now or datetime.now(timezone.utc)
    started = attempt.started_at
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    elapsed = max(0, int((now - started).total_seconds()))
    if attempt.duration_minutes:
        elapsed = min(elapsed, attempt.duration_minutes * 60)

    correct = incorrect = answered = 0
    score = 0.0
    for mcq_id in attempt.question_ids or []:
        answer = answers.get(mcq_id)
        if not answer:
            continue
        snapshot = answer.question_snapshot or {}
        mcq = mcqs.get(mcq_id)
        correct_option = snapshot.get("correct_option", mcq.correct_option if mcq else None)
        answer.is_correct = bool(
            answer.selected_option and correct_option and answer.selected_option == correct_option
        )
        if answer.selected_option:
            answered += 1
            if answer.is_correct:
                correct += 1
                answer.awarded_points = 1.0
            else:
                incorrect += 1
                answer.awarded_points = (
                    -attempt.negative_marking_value if attempt.negative_marking_enabled else 0.0
                )
            score += answer.awarded_points
        else:
            answer.awarded_points = 0.0

    total = len(attempt.question_ids or [])
    attempt.answered_count = answered
    attempt.correct_count = correct
    attempt.incorrect_count = incorrect
    attempt.unattempted_count = max(total - answered, 0)
    attempt.total_score = round(score, 2)
    attempt.score_percent = max(0, round((score / total) * 100)) if total else 0
    attempt.time_spent_seconds = elapsed
    attempt.status = "completed"
    attempt.submitted_at = now
    db.commit()
    db.refresh(attempt)


@router.get("/filters")
def exam_filters(
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
) -> dict:
    cats = db.scalars(select(Category).order_by(Category.display_order, Category.id)).all()
    tags: set[str] = set()
    for raw_tags in db.scalars(select(MCQ.tags).where(MCQ.status == McqStatus.PUBLISHED)).all():
        if isinstance(raw_tags, list):
            tags.update(str(tag).strip() for tag in raw_tags if str(tag).strip())
    return {
        "categories": [
            {"id": cat.id, "name": cat.name, "short_code": cat.short_code} for cat in cats
        ],
        "topics": sorted(tags, key=str.lower),
        "exam_types": sorted(EXAM_TYPES),
    }


def _latest_attempt_status(db: Session, user_id: str) -> dict[str, bool]:
    latest: dict[str, tuple[datetime, bool]] = {}
    practice_rows = db.execute(
        select(PracticeRecord.mcq_id, PracticeRecord.is_correct, PracticeRecord.answered_at)
        .where(PracticeRecord.user_id == user_id)
        .order_by(desc(PracticeRecord.answered_at))
    ).all()
    for mcq_id, is_correct, timestamp in practice_rows:
        latest.setdefault(mcq_id, (timestamp, bool(is_correct)))

    exam_rows = db.execute(
        select(ExamAnswer.mcq_id, ExamAnswer.is_correct, ExamAnswer.answered_at)
        .join(ExamAttempt, ExamAttempt.id == ExamAnswer.attempt_id)
        .where(
            ExamAttempt.user_id == user_id,
            ExamAttempt.status == "completed",
            ExamAnswer.selected_option.is_not(None),
        )
        .order_by(desc(ExamAnswer.answered_at))
    ).all()
    for mcq_id, is_correct, timestamp in exam_rows:
        current = latest.get(mcq_id)
        if current is None or timestamp > current[0]:
            latest[mcq_id] = (timestamp, bool(is_correct))
    return {mcq_id: result[1] for mcq_id, result in latest.items()}


def _build_questions(db: Session, payload: ExamStartRequest, user: User) -> list[MCQ]:
    exam_type = payload.exam_type or ("practice" if payload.mode == "practice" else "full_mock")
    statement = select(MCQ).where(MCQ.status == McqStatus.PUBLISHED)
    if payload.category_ids:
        valid_ids = set(db.scalars(select(Category.id).where(Category.id.in_(payload.category_ids))).all())
        if valid_ids != set(payload.category_ids):
            raise HTTPException(status_code=400, detail="One or more selected subjects do not exist.")
        statement = statement.where(MCQ.category_id.in_(payload.category_ids))
    if payload.difficulty:
        statement = statement.where(MCQ.difficulty == payload.difficulty)
    pool = list(db.scalars(statement).all())

    if payload.topics:
        requested = {topic.casefold() for topic in payload.topics}
        pool = [mcq for mcq in pool if requested.intersection(tag.casefold() for tag in _tags(mcq))]

    if exam_type == "image_based":
        pool = [mcq for mcq in pool if mcq.question_image_url]
    elif exam_type == "clinical_case":
        pool = [
            mcq for mcq in pool
            if {"clinical-case", "case-based", "clinical case"}.intersection(
                tag.casefold() for tag in _tags(mcq)
            )
            or any(
                marker in mcq.question_text.casefold()
                for marker in ("presents with", "year-old", "year old", "clinical case")
            )
        ]

    if exam_type == "bookmarked":
        bookmarked = set(
            db.scalars(select(Bookmark.mcq_id).where(Bookmark.user_id == user.id)).all()
        )
        pool = [mcq for mcq in pool if mcq.id in bookmarked]
    elif exam_type == "incorrect":
        latest = _latest_attempt_status(db, user.id)
        pool = [mcq for mcq in pool if latest.get(mcq.id) is False]

    if not payload.include_attempted:
        attempted_ids = set(
            db.scalars(select(PracticeRecord.mcq_id).where(PracticeRecord.user_id == user.id)).all()
        )
        attempted_ids.update(
            db.scalars(
                select(ExamAnswer.mcq_id)
                .join(ExamAttempt, ExamAttempt.id == ExamAnswer.attempt_id)
                .where(
                    ExamAttempt.user_id == user.id,
                    ExamAnswer.selected_option.is_not(None),
                )
            ).all()
        )
        pool = [mcq for mcq in pool if mcq.id not in attempted_ids]

    if not pool:
        raise HTTPException(status_code=400, detail="No published MCQs match your selected exam filters.")
    random.shuffle(pool)
    if exam_type == "full_mock":
        by_subject: dict[int, list[MCQ]] = {}
        for mcq in pool:
            by_subject.setdefault(mcq.category_id, []).append(mcq)
        subject_ids = list(by_subject)
        random.shuffle(subject_ids)
        selected: list[MCQ] = []
        while len(selected) < payload.question_count:
            for subject_id in subject_ids:
                if by_subject[subject_id] and len(selected) < payload.question_count:
                    selected.append(by_subject[subject_id].pop())
            if not any(by_subject.values()):
                break
        random.shuffle(selected)
        return selected
    return pool[: payload.question_count]


@router.post("/start", status_code=status.HTTP_201_CREATED)
def start_exam(
    payload: ExamStartRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    mcqs = _build_questions(db, payload, current_user)
    category_map = _cat_map(db)
    question_ids = [mcq.id for mcq in mcqs]
    exam_type = payload.exam_type or ("practice" if payload.mode == "practice" else "full_mock")
    title = (payload.title or "").strip() or {
        "practice": "Practice Session",
        "timed": "Timed Examination",
        "full_mock": "Full Mock Examination",
        "subject": "Subject Examination",
        "topic": "Topic Examination",
        "incorrect": "Incorrect MCQ Examination",
        "bookmarked": "Bookmarked MCQ Examination",
        "random": "Random Mixed Examination",
        "image_based": "Image-Based Examination",
        "clinical_case": "Clinical Case Examination",
    }[exam_type]
    mode = "practice" if exam_type == "practice" else "mock"
    duration = None if mode == "practice" else payload.duration_minutes
    attempt = ExamAttempt(
        user_id=current_user.id,
        mode=mode,
        exam_type=exam_type,
        title=title,
        category_ids=payload.category_ids or [],
        question_ids=question_ids,
        filter_settings={
            "topics": payload.topics,
            "difficulty": payload.difficulty.value if payload.difficulty else None,
            "include_attempted": payload.include_attempted,
        },
        negative_marking_enabled=payload.negative_marking_enabled and mode != "practice",
        negative_marking_value=payload.negative_marking_value,
        include_attempted=payload.include_attempted,
        total_questions=len(question_ids),
        duration_minutes=duration,
        status="in_progress",
    )
    db.add(attempt)
    db.flush()

    questions = []
    for mcq in mcqs:
        option_order = list((mcq.options or {}).keys())
        random.shuffle(option_order)
        snapshot = _snapshot(mcq, category_map.get(mcq.category_id))
        answer = ExamAnswer(
            attempt_id=attempt.id,
            mcq_id=mcq.id,
            selected_option=None,
            option_order=option_order,
            question_snapshot=snapshot,
            is_correct=False,
            is_flagged=False,
        )
        db.add(answer)
        questions.append(_serialize_question(mcq, snapshot, answer))

    db.commit()
    db.refresh(attempt)
    return {
        "attempt_id": attempt.id,
        "title": attempt.title,
        "mode": attempt.mode,
        "exam_type": attempt.exam_type,
        "total_questions": attempt.total_questions,
        "duration_minutes": attempt.duration_minutes,
        "negative_marking_enabled": attempt.negative_marking_enabled,
        "negative_marking_value": attempt.negative_marking_value,
        "status": attempt.status,
        "started_at": attempt.started_at.isoformat(),
        "questions": questions,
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
        .limit(100)
    ).all()
    return [
        {
            "id": attempt.id,
            "title": attempt.title,
            "mode": attempt.mode,
            "exam_type": attempt.exam_type,
            "total_questions": attempt.total_questions,
            "answered_count": attempt.answered_count,
            "correct_count": attempt.correct_count,
            "incorrect_count": attempt.incorrect_count,
            "unattempted_count": attempt.unattempted_count,
            "total_score": attempt.total_score,
            "score_percent": attempt.score_percent,
            "duration_minutes": attempt.duration_minutes,
            "time_spent_seconds": attempt.time_spent_seconds,
            "status": attempt.status,
            "started_at": attempt.started_at.isoformat() if attempt.started_at else None,
            "submitted_at": attempt.submitted_at.isoformat() if attempt.submitted_at else None,
        }
        for attempt in attempts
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

    answers, mcqs, categories = _load_attempt_rows(db, attempt)
    if attempt.status == "in_progress" and _attempt_expired(attempt):
        _complete_attempt(db, attempt, answers, mcqs)
    if attempt.status == "completed":
        return _make_result(attempt, answers, mcqs)

    questions = []
    for mcq_id in attempt.question_ids or []:
        answer = answers.get(mcq_id)
        if answer:
            snapshot = answer.question_snapshot or (
                _snapshot(mcqs[mcq_id], categories.get(mcqs[mcq_id].category_id))
                if mcq_id in mcqs
                else {}
            )
            questions.append(
                _serialize_question(
                    mcqs.get(mcq_id),
                    snapshot,
                    answer,
                )
            )
    elapsed = max(
        0,
        int(
            (
                datetime.now(timezone.utc)
                - (
                    attempt.started_at.replace(tzinfo=timezone.utc)
                    if attempt.started_at.tzinfo is None
                    else attempt.started_at
                )
            ).total_seconds()
        ),
    )
    return {
        "attempt_id": attempt.id,
        "title": attempt.title,
        "mode": attempt.mode,
        "exam_type": attempt.exam_type,
        "total_questions": attempt.total_questions,
        "duration_minutes": attempt.duration_minutes,
        "elapsed_seconds": elapsed,
        "remaining_seconds": (
            max(attempt.duration_minutes * 60 - elapsed, 0)
            if attempt.duration_minutes
            else None
        ),
        "status": attempt.status,
        "started_at": attempt.started_at.isoformat(),
        "questions": questions,
    }


@router.patch("/{attempt_id}/answer")
def save_exam_answer(
    attempt_id: str,
    payload: ExamSaveAnswerRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    attempt = db.scalar(
        select(ExamAttempt)
        .where(ExamAttempt.id == attempt_id, ExamAttempt.user_id == current_user.id)
        .with_for_update()
    )
    if not attempt:
        raise HTTPException(status_code=404, detail="Exam attempt not found.")
    if attempt.status == "completed":
        raise HTTPException(status_code=409, detail="This examination has already been submitted.")
    answers, mcqs, _categories = _load_attempt_rows(db, attempt)
    if _attempt_expired(attempt):
        _complete_attempt(db, attempt, answers, mcqs)
        raise HTTPException(status_code=409, detail="Examination time expired; the attempt was submitted.")

    answer = answers.get(payload.mcq_id)
    if not answer:
        raise HTTPException(status_code=404, detail="Question not part of this examination.")
    if "selected_option" in payload.model_fields_set:
        selected = payload.selected_option.strip().upper() if payload.selected_option else None
        valid_options = set((answer.question_snapshot or {}).get("options", {}))
        if selected and selected not in valid_options:
            raise HTTPException(status_code=400, detail="Selected option is not valid for this question.")
        answer.selected_option = selected
        answer.answered_at = datetime.now(timezone.utc)
        snapshot = answer.question_snapshot or {}
        answer.is_correct = bool(selected and selected == snapshot.get("correct_option"))
    if payload.is_flagged is not None:
        answer.is_flagged = payload.is_flagged

    db.commit()
    response = {
        "attempt_id": attempt.id,
        "mcq_id": answer.mcq_id,
        "selected_option": answer.selected_option,
        "is_flagged": answer.is_flagged,
    }
    if attempt.mode == "practice" and answer.selected_option:
        response.update(
            {
                "correct_option": (answer.question_snapshot or {}).get("correct_option"),
                "is_correct": answer.is_correct,
                "explanation": (answer.question_snapshot or {}).get("explanation", ""),
                "explanation_image_url": (answer.question_snapshot or {}).get("explanation_image_url"),
                "reference": (answer.question_snapshot or {}).get("reference"),
                "option_explanations": (answer.question_snapshot or {}).get("option_explanations") or {},
            }
        )
    return response


@router.post("/{attempt_id}/submit")
def submit_exam(
    attempt_id: str,
    _payload: ExamSubmitRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    attempt = db.scalar(
        select(ExamAttempt)
        .where(ExamAttempt.id == attempt_id, ExamAttempt.user_id == current_user.id)
        .with_for_update()
    )
    if not attempt:
        raise HTTPException(status_code=404, detail="Exam attempt not found.")

    answers, mcqs, _categories = _load_attempt_rows(db, attempt)
    if attempt.status != "completed":
        _complete_attempt(db, attempt, answers, mcqs)
    return _make_result(attempt, answers, mcqs)
