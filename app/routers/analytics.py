"""Personal & admin analytics endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import case, desc, func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.entities import (
    Bookmark,
    Category,
    ExamAttempt,
    MCQ,
    McqStatus,
    PdfUpload,
    PracticeRecord,
    User,
    UserRole,
)
from app.utils.deps import get_current_user

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.get("/overview")
def overview_analytics(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    total_published_mcqs = (
        db.scalar(select(func.count(MCQ.id)).where(MCQ.status == McqStatus.PUBLISHED)) or 0
    )
    total_categories = db.scalar(select(func.count(Category.id))) or 0

    practice_totals = db.execute(
        select(
            func.count(PracticeRecord.id),
            func.sum(case((PracticeRecord.is_correct.is_(True), 1), else_=0)),
        ).where(PracticeRecord.user_id == current_user.id)
    ).one()
    practiced_count = int(practice_totals[0] or 0)
    practiced_correct = int(practice_totals[1] or 0)
    accuracy_percent = round((practiced_correct / practiced_count) * 100) if practiced_count else 0

    bookmarks_count = (
        db.scalar(select(func.count(Bookmark.id)).where(Bookmark.user_id == current_user.id)) or 0
    )
    completed_exams = db.scalars(
        select(ExamAttempt)
        .where(ExamAttempt.user_id == current_user.id, ExamAttempt.status == "completed")
        .order_by(desc(ExamAttempt.submitted_at))
        .limit(10)
    ).all()
    exams_count = (
        db.scalar(
            select(func.count(ExamAttempt.id)).where(
                ExamAttempt.user_id == current_user.id, ExamAttempt.status == "completed"
            )
        )
        or 0
    )
    avg_exam_score = (
        round(sum(e.score_percent for e in completed_exams) / len(completed_exams))
        if completed_exams
        else 0
    )

    # Category-level accuracy
    cats = db.scalars(select(Category).order_by(Category.display_order, Category.id)).all()
    cat_stats_rows = db.execute(
        select(
            PracticeRecord.category_id,
            func.count(PracticeRecord.id),
            func.sum(case((PracticeRecord.is_correct.is_(True), 1), else_=0)),
        )
        .where(PracticeRecord.user_id == current_user.id)
        .group_by(PracticeRecord.category_id)
    ).all()
    cat_stats_map = {
        cid: (int(att or 0), int(corr or 0)) for cid, att, corr in cat_stats_rows
    }
    cat_mcq_counts = dict(
        db.execute(
            select(MCQ.category_id, func.count(MCQ.id))
            .where(MCQ.status == McqStatus.PUBLISHED)
            .group_by(MCQ.category_id)
        ).all()
    )

    categories_perf = []
    for c in cats:
        att, corr = cat_stats_map.get(c.id, (0, 0))
        categories_perf.append(
            {
                "category_id": c.id,
                "name": c.name,
                "short_code": c.short_code,
                "mcq_count": int(cat_mcq_counts.get(c.id, 0)),
                "attempted": att,
                "correct": corr,
                "accuracy_percent": round((corr / att) * 100) if att else 0,
            }
        )

    result = {
        "total_published_mcqs": int(total_published_mcqs),
        "total_categories": int(total_categories),
        "practiced_count": practiced_count,
        "accuracy_percent": accuracy_percent,
        "bookmarks_count": int(bookmarks_count),
        "mock_exams_taken": int(exams_count),
        "avg_exam_score": avg_exam_score,
        "category_performance": categories_perf,
        "recent_exams": [
            {
                "id": e.id,
                "title": e.title,
                "score_percent": e.score_percent,
                "correct_count": e.correct_count,
                "total_questions": e.total_questions,
                "submitted_at": e.submitted_at.isoformat() if e.submitted_at else None,
            }
            for e in completed_exams[:5]
        ],
    }

    if current_user.role in (UserRole.SUPER_ADMIN, UserRole.AUTHORIZED_EDITOR):
        result["editorial"] = {
            "total_mcqs": int(db.scalar(select(func.count(MCQ.id))) or 0),
            "draft_mcqs": int(
                db.scalar(select(func.count(MCQ.id)).where(MCQ.status == McqStatus.DRAFT)) or 0
            ),
            "pdf_uploads_count": int(db.scalar(select(func.count(PdfUpload.id))) or 0),
        }
    if current_user.role == UserRole.SUPER_ADMIN:
        result["admin"] = {
            "total_users": int(db.scalar(select(func.count(User.id))) or 0),
            "editors_count": int(
                db.scalar(select(func.count(User.id)).where(User.role == UserRole.AUTHORIZED_EDITOR))
                or 0
            ),
            "readers_count": int(
                db.scalar(select(func.count(User.id)).where(User.role == UserRole.READER)) or 0
            ),
        }

    return result
