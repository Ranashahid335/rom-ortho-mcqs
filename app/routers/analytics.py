"""R4 Performance Analytics Dashboard endpoints backed 100% by PostgreSQL records."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.entities import (
    Bookmark,
    Category,
    ExamAnswer,
    ExamAttempt,
    MCQ,
    McqStatus,
    PdfUpload,
    PracticeRecord,
    User,
    UserRole,
)
from app.models.learning import UserMcqSpacedRepetition
from app.utils.deps import get_current_user

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _build_r4_metrics(db: Session, user: User) -> dict[str, Any]:
    uid = user.id
    now = _utcnow()

    cats = db.scalars(select(Category).order_by(Category.display_order, Category.id)).all()
    cat_map = {c.id: c for c in cats}

    practice_rows = db.scalars(
        select(PracticeRecord)
        .where(PracticeRecord.user_id == uid)
        .order_by(PracticeRecord.answered_at.asc())
    ).all()

    user_attempts = db.scalars(
        select(ExamAttempt)
        .where(ExamAttempt.user_id == uid)
        .order_by(desc(ExamAttempt.started_at))
    ).all()
    attempt_map = {a.id: a for a in user_attempts}

    exam_answer_rows = (
        db.scalars(
            select(ExamAnswer)
            .where(ExamAnswer.attempt_id.in_(list(attempt_map.keys())))
            .order_by(ExamAnswer.answered_at.asc().nulls_last())
        ).all()
        if attempt_map
        else []
    )

    all_mcq_ids = {r.mcq_id for r in practice_rows} | {a.mcq_id for a in exam_answer_rows}
    mcq_map = (
        {m.id: m for m in db.scalars(select(MCQ).where(MCQ.id.in_(list(all_mcq_ids)))).all()}
        if all_mcq_ids
        else {}
    )

    events: list[dict[str, Any]] = []
    for r in practice_rows:
        m = mcq_map.get(r.mcq_id)
        events.append(
            {
                "mcq_id": r.mcq_id,
                "category_id": r.category_id or (m.category_id if m else None),
                "topic": (getattr(m, "subtopic", None) or (m.tags[0] if m and isinstance(m.tags, list) and m.tags else None) or "General"),
                "difficulty": (m.difficulty if m and m.difficulty else "medium").lower(),
                "is_correct": bool(r.is_correct),
                "is_skipped": False,
                "timestamp": _as_utc(r.answered_at),
            }
        )

    for ans in exam_answer_rows:
        att = attempt_map.get(ans.attempt_id)
        m = mcq_map.get(ans.mcq_id)
        ts = _as_utc(ans.answered_at) or (_as_utc(att.submitted_at) if att else None) or (_as_utc(att.started_at) if att else None)
        skipped = ans.selected_option is None or str(ans.selected_option).strip() == ""
        events.append(
            {
                "mcq_id": ans.mcq_id,
                "category_id": m.category_id if m else None,
                "topic": (getattr(m, "subtopic", None) or (m.tags[0] if m and isinstance(m.tags, list) and m.tags else None) or "General"),
                "difficulty": (m.difficulty if m and m.difficulty else "medium").lower(),
                "is_correct": bool(ans.is_correct) and not skipped,
                "is_skipped": skipped,
                "timestamp": ts,
            }
        )

    events.sort(key=lambda e: e["timestamp"] or datetime.min.replace(tzinfo=timezone.utc))

    seen_mcqs: set[str] = set()
    first_total = first_correct = repeat_total = repeat_correct = 0
    total_correct = total_incorrect = total_skipped = 0

    cat_stats: dict[int, dict[str, int]] = defaultdict(lambda: {"attempted": 0, "correct": 0, "first_att": 0, "first_corr": 0, "repeat_att": 0, "repeat_corr": 0})
    topic_stats: dict[tuple[int | None, str], dict[str, int]] = defaultdict(lambda: {"attempted": 0, "correct": 0})
    diff_stats: dict[str, dict[str, int]] = defaultdict(lambda: {"attempted": 0, "correct": 0})
    daily_map: dict[str, dict[str, int]] = defaultdict(lambda: {"attempted": 0, "correct": 0})
    weekly_map: dict[str, dict[str, int]] = defaultdict(lambda: {"attempted": 0, "correct": 0})

    for ev in events:
        if ev["is_skipped"]:
            total_skipped += 1
            continue
        is_first = ev["mcq_id"] not in seen_mcqs
        seen_mcqs.add(ev["mcq_id"])
        total_correct += int(ev["is_correct"])
        total_incorrect += int(not ev["is_correct"])
        if is_first:
            first_total += 1
            first_correct += int(ev["is_correct"])
        else:
            repeat_total += 1
            repeat_correct += int(ev["is_correct"])

        cid = ev["category_id"]
        if cid is not None:
            cs = cat_stats[cid]
            cs["attempted"] += 1
            cs["correct"] += int(ev["is_correct"])
            if is_first:
                cs["first_att"] += 1
                cs["first_corr"] += int(ev["is_correct"])
            else:
                cs["repeat_att"] += 1
                cs["repeat_corr"] += int(ev["is_correct"])

        topic_stats[(cid, ev["topic"])]["attempted"] += 1
        topic_stats[(cid, ev["topic"])]["correct"] += int(ev["is_correct"])
        dkey = ev["difficulty"] if ev["difficulty"] in ("easy", "medium", "hard") else "medium"
        diff_stats[dkey]["attempted"] += 1
        diff_stats[dkey]["correct"] += int(ev["is_correct"])

        ts = ev["timestamp"]
        if ts is not None:
            d_str = ts.strftime("%Y-%m-%d")
            daily_map[d_str]["attempted"] += 1
            daily_map[d_str]["correct"] += int(ev["is_correct"])
            w_str = (ts - timedelta(days=ts.weekday())).strftime("%Y-%m-%d")
            weekly_map[w_str]["attempted"] += 1
            weekly_map[w_str]["correct"] += int(ev["is_correct"])

    for att in user_attempts:
        if att.status == "completed" and (att.unattempted_count or 0) > 0:
            recorded_for_att = sum(1 for a in exam_answer_rows if a.attempt_id == att.id)
            if recorded_for_att < (att.total_questions or 0):
                total_skipped += max(0, (att.total_questions or 0) - recorded_for_att - int(att.unattempted_count or 0))

    total_attempted = total_correct + total_incorrect
    overall_accuracy = round((total_correct / total_attempted) * 100) if total_attempted else 0
    first_accuracy = round((first_correct / first_total) * 100) if first_total else 0
    repeat_accuracy = round((repeat_correct / repeat_total) * 100) if repeat_total else 0

    exam_seconds = sum(int(a.time_spent_seconds or 0) for a in user_attempts)
    practice_seconds = 0
    prev_p_ts: datetime | None = None
    for r in practice_rows:
        ts = _as_utc(r.answered_at)
        if ts is not None:
            if prev_p_ts is not None:
                gap = (ts - prev_p_ts).total_seconds()
                practice_seconds += int(gap) if 2 <= gap <= 300 else 45
            else:
                practice_seconds += 45
            prev_p_ts = ts

    total_study_seconds = exam_seconds + practice_seconds
    avg_response_seconds = round(total_study_seconds / total_attempted, 1) if total_attempted else 0.0

    cat_mcq_counts = dict(
        db.execute(
            select(MCQ.category_id, func.count(MCQ.id))
            .where(MCQ.status == McqStatus.PUBLISHED)
            .group_by(MCQ.category_id)
        ).all()
    )

    categories_perf = []
    for c in cats:
        cs = cat_stats[c.id]
        att, corr = cs["attempted"], cs["correct"]
        categories_perf.append(
            {
                "category_id": c.id,
                "name": c.name,
                "short_code": c.short_code,
                "mcq_count": int(cat_mcq_counts.get(c.id, 0)),
                "attempted": att,
                "correct": corr,
                "accuracy_percent": round((corr / att) * 100) if att else 0,
                "first_attempt_accuracy": round((cs["first_corr"] / cs["first_att"]) * 100) if cs["first_att"] else 0,
                "repeat_attempt_accuracy": round((cs["repeat_corr"] / cs["repeat_att"]) * 100) if cs["repeat_att"] else 0,
            }
        )

    attempted_cats = [c for c in categories_perf if c["attempted"] > 0]
    sorted_by_acc = sorted(attempted_cats, key=lambda x: (x["accuracy_percent"], x["attempted"]), reverse=True)
    strongest_subjects = sorted_by_acc[:3]
    weakest_subjects = list(reversed(sorted_by_acc[-3:])) if len(sorted_by_acc) > 1 else sorted_by_acc

    topics_perf = [
        {
            "category_id": cid,
            "category_name": cat_map[cid].name if cid in cat_map else "General",
            "topic": tname,
            "attempted": ts_data["attempted"],
            "correct": ts_data["correct"],
            "accuracy_percent": round((ts_data["correct"] / ts_data["attempted"]) * 100) if ts_data["attempted"] else 0,
        }
        for (cid, tname), ts_data in sorted(topic_stats.items(), key=lambda kv: kv[1]["attempted"], reverse=True)[:20]
    ]

    difficulty_perf = [
        {
            "difficulty": dk,
            "attempted": diff_stats[dk]["attempted"],
            "correct": diff_stats[dk]["correct"],
            "accuracy_percent": round((diff_stats[dk]["correct"] / diff_stats[dk]["attempted"]) * 100) if diff_stats[dk]["attempted"] else 0,
        }
        for dk in ("easy", "medium", "hard")
    ]

    daily_trend = []
    for offset in range(13, -1, -1):
        d_str = (now - timedelta(days=offset)).strftime("%Y-%m-%d")
        row = daily_map[d_str]
        daily_trend.append({"date": d_str, "attempted": row["attempted"], "correct": row["correct"], "accuracy_percent": round((row["correct"] / row["attempted"]) * 100) if row["attempted"] else 0})

    cur_wk = now - timedelta(days=now.weekday())
    weekly_trend = []
    for w_off in range(7, -1, -1):
        w_str = (cur_wk - timedelta(weeks=w_off)).strftime("%Y-%m-%d")
        row = weekly_map[w_str]
        weekly_trend.append({"week_start": w_str, "attempted": row["attempted"], "correct": row["correct"], "accuracy_percent": round((row["correct"] / row["attempted"]) * 100) if row["attempted"] else 0})

    r7_att = sum(d["attempted"] for d in daily_trend[7:])
    r7_corr = sum(d["correct"] for d in daily_trend[7:])
    p7_att = sum(d["attempted"] for d in daily_trend[:7])
    p7_corr = sum(d["correct"] for d in daily_trend[:7])
    r7_acc = round((r7_corr / r7_att) * 100) if r7_att else 0
    p7_acc = round((p7_corr / p7_att) * 100) if p7_att else 0
    improvement_delta = r7_acc - p7_acc if (r7_att and p7_att) else 0

    due_revision_count = int(
        db.scalar(
            select(func.count(UserMcqSpacedRepetition.id)).where(
                UserMcqSpacedRepetition.user_id == uid,
                UserMcqSpacedRepetition.next_review_at <= now,
            )
        )
        or 0
    )

    recommendations: list[dict[str, str]] = []
    if due_revision_count > 0:
        recommendations.append({"priority": "high", "title": f"Review {due_revision_count} Due Spaced-Repetition Card(s)", "detail": "Cards scheduled by R3 spaced repetition are due today.", "action_route": "/learning", "action_label": "Start Due Revision"})
    for w in weakest_subjects[:2]:
        if w["accuracy_percent"] < 75:
            recommendations.append({"priority": "medium", "title": f"Strengthen {w['name']} ({w['accuracy_percent']}% accuracy)", "detail": f"{w['correct']}/{w['attempted']} correct. Re-attempt incorrect items in Learning Hub.", "action_route": "/learning", "action_label": "Open Learning Hub"})
    if total_attempted == 0:
        recommendations.append({"priority": "info", "title": "Complete Your First Practice Set", "detail": "Attempt MCQs to unlock real-time accuracy, speed, and subject analytics.", "action_route": "/practice", "action_label": "Start Practice"})

    completed_exams = [a for a in user_attempts if a.status == "completed"]
    avg_exam_score = round(sum(e.score_percent for e in completed_exams) / len(completed_exams)) if completed_exams else 0
    bookmarks_count = int(db.scalar(select(func.count(Bookmark.id)).where(Bookmark.user_id == uid)) or 0)

    return {
        "total_published_mcqs": int(db.scalar(select(func.count(MCQ.id)).where(MCQ.status == McqStatus.PUBLISHED)) or 0),
        "total_categories": len(cats),
        "practiced_count": len(all_mcq_ids),
        "unique_mcqs_attempted": len(seen_mcqs),
        "accuracy_percent": overall_accuracy,
        "bookmarks_count": bookmarks_count,
        "mock_exams_taken": len(completed_exams),
        "avg_exam_score": avg_exam_score,
        "ratio": {"correct": total_correct, "incorrect": total_incorrect, "skipped": total_skipped},
        "study_time": {"total_seconds": total_study_seconds, "exam_seconds": exam_seconds, "practice_seconds": practice_seconds, "avg_response_seconds": avg_response_seconds},
        "attempt_distinction": {
            "first_attempt": {"attempted": first_total, "correct": first_correct, "accuracy_percent": first_accuracy},
            "repeat_attempt": {"attempted": repeat_total, "correct": repeat_correct, "accuracy_percent": repeat_accuracy},
        },
        "improvement": {"recent_7d_accuracy": r7_acc, "prior_7d_accuracy": p7_acc, "delta_percent": improvement_delta},
        "category_performance": categories_perf,
        "topic_performance": topics_perf,
        "difficulty_performance": difficulty_perf,
        "strongest_subjects": strongest_subjects,
        "weakest_subjects": weakest_subjects,
        "daily_trend": daily_trend,
        "weekly_trend": weekly_trend,
        "due_revision_count": due_revision_count,
        "recommendations": recommendations,
        "recent_exams": [
            {
                "id": e.id,
                "title": e.title,
                "mode": e.mode,
                "exam_type": getattr(e, "exam_type", e.mode),
                "status": e.status,
                "score_percent": e.score_percent,
                "total_score": getattr(e, "total_score", None),
                "correct_count": e.correct_count,
                "incorrect_count": getattr(e, "incorrect_count", None),
                "unattempted_count": getattr(e, "unattempted_count", None),
                "total_questions": e.total_questions,
                "time_spent_seconds": e.time_spent_seconds,
                "submitted_at": e.submitted_at.isoformat() if e.submitted_at else None,
            }
            for e in user_attempts[:25]
        ],
    }


@router.get("/overview")
def overview_analytics(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)) -> dict[str, Any]:
    result = _build_r4_metrics(db, current_user)
    if current_user.role in (UserRole.SUPER_ADMIN, UserRole.AUTHORIZED_EDITOR):
        result["editorial"] = {
            "total_mcqs": int(db.scalar(select(func.count(MCQ.id))) or 0),
            "draft_mcqs": int(db.scalar(select(func.count(MCQ.id)).where(MCQ.status == McqStatus.DRAFT)) or 0),
            "pdf_uploads_count": int(db.scalar(select(func.count(PdfUpload.id))) or 0),
        }
    if current_user.role == UserRole.SUPER_ADMIN:
        result["admin"] = {
            "total_users": int(db.scalar(select(func.count(User.id))) or 0),
            "editors_count": int(db.scalar(select(func.count(User.id)).where(User.role == UserRole.AUTHORIZED_EDITOR)) or 0),
            "readers_count": int(db.scalar(select(func.count(User.id)).where(User.role == UserRole.READER)) or 0),
        }
    return result


@router.get("/performance")
def detailed_performance_analytics(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)) -> dict[str, Any]:
    return _build_r4_metrics(db, current_user)
