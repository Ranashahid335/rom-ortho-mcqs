from __future__ import annotations

import hashlib
from collections import defaultdict
from datetime import date, datetime, timezone
from typing import Any, Optional
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.entities import Bookmark, Category, ExamAnswer, ExamAttempt, MCQ, McqStatus, User
from app.utils.deps import get_current_user

router = APIRouter(prefix="/api/dashboard", tags=["Increment 1 Premium Dashboard"])


class DailyTargetIn(BaseModel):
    daily_target: int = Field(..., ge=5, le=200)


def _is_pub_filter():
    return (MCQ.publication_status == "published") | (
        MCQ.publication_status.is_(None) & (MCQ.status == McqStatus.PUBLISHED)
    )


def _safe_scalar(db: Session, sql: str, params: dict, default: Any = 0) -> Any:
    try:
        val = db.execute(text(sql), params).scalar()
        return default if val is None else val
    except Exception:
        db.rollback()
        return default


def _safe_rows(db: Session, sql: str, params: dict) -> list[dict]:
    try:
        return [dict(r) for r in db.execute(text(sql), params).mappings().all()]
    except Exception:
        db.rollback()
        return []


@router.post("/daily-target")
def set_daily_target(
    payload: DailyTargetIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    uid = str(user.id)
    updated = _safe_scalar(
        db,
        "UPDATE user_preferences SET daily_mcq_target = :t WHERE user_id = :u RETURNING daily_mcq_target",
        {"t": payload.daily_target, "u": uid},
        None,
    )
    if updated is None:
        try:
            db.execute(
                text("INSERT INTO user_preferences (user_id, daily_mcq_target) VALUES (:u, :t) ON CONFLICT (user_id) DO UPDATE SET daily_mcq_target = :t"),
                {"u": uid, "t": payload.daily_target},
            )
            db.commit()
        except Exception:
            db.rollback()
    else:
        db.commit()
    return {"daily_target": payload.daily_target}


@router.get("/summary")
def get_premium_dashboard(
    local_date: Optional[str] = Query(None, description="YYYY-MM-DD in user's local timezone"),
    tz_offset_minutes: int = Query(0, description="Client getTimezoneOffset() in minutes"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    uid = str(user.id)
    today_str = local_date or datetime.now(timezone.utc).date().isoformat()
    try:
        date.fromisoformat(today_str)
    except ValueError:
        today_str = datetime.now(timezone.utc).date().isoformat()

    # 1. Load all answered MCQs for this user strictly ordered chronologically (earliest = first attempt)
    ans_rows = db.execute(
        select(
            ExamAnswer.id,
            ExamAnswer.mcq_id,
            ExamAnswer.selected_option,
            ExamAnswer.is_correct,
            ExamAnswer.answered_at,
            ExamAttempt.mode,
            ExamAttempt.id.label("attempt_id"),
        )
        .join(ExamAttempt, ExamAttempt.id == ExamAnswer.attempt_id)
        .where(ExamAttempt.user_id == uid, ExamAnswer.selected_option.is_not(None))
        .order_by(ExamAnswer.answered_at.asc(), ExamAnswer.id.asc())
    ).all()

    total_attempts = len(ans_rows)
    overall_correct = sum(1 for r in ans_rows if r.is_correct)
    first_attempt_map: dict[str, Any] = {}
    today_unique_mcqs: set[str] = set()

    for r in ans_rows:
        mid = str(r.mcq_id)
        if mid not in first_attempt_map:
            first_attempt_map[mid] = r
        if r.answered_at:
            dt = r.answered_at if r.answered_at.tzinfo else r.answered_at.replace(tzinfo=timezone.utc)
            local_dt = datetime.fromtimestamp(dt.timestamp() - tz_offset_minutes * 60, tz=timezone.utc)
            if local_dt.date().isoformat() == today_str:
                today_unique_mcqs.add(mid)

    unique_attempted = len(first_attempt_map)
    first_correct = sum(1 for r in first_attempt_map.values() if r.is_correct)
    first_accuracy = round((first_correct / unique_attempted) * 100, 1) if unique_attempted else 0.0
    overall_accuracy = round((overall_correct / total_attempts) * 100, 1) if total_attempts else 0.0

    # 2. Daily Target (user-specific preference or default 20)
    daily_target = int(_safe_scalar(db, "SELECT daily_mcq_target FROM user_preferences WHERE user_id = :u", {"u": uid}, 20) or 20)
    completed_today = len(today_unique_mcqs)
    remaining_today = max(0, daily_target - completed_today)

    # 3. Mock & All Examinations (strictly user-scoped)
    attempts = db.scalars(
        select(ExamAttempt).where(ExamAttempt.user_id == uid).order_by(ExamAttempt.started_at.desc())
    ).all()
    completed_mocks = [a for a in attempts if a.mode == "mock" and a.status in ("submitted", "expired", "completed")]
    avg_exam_score = round(sum(float(a.score_percent or 0) for a in completed_mocks) / len(completed_mocks), 1) if completed_mocks else 0.0

    in_progress = next((a for a in attempts if a.status == "in_progress"), None)
    recent_exams = [
        {
            "id": a.id,
            "title": a.title or ("Mock Exam" if a.mode == "mock" else "Practice Session"),
            "mode": a.mode,
            "date": (a.submitted_at or a.started_at).isoformat() if (a.submitted_at or a.started_at) else None,
            "total_questions": a.total_questions,
            "score": a.total_score,
            "percentage": round(float(a.score_percent or 0), 1),
            "duration_minutes": a.duration_minutes,
            "status": a.status,
        }
        for a in attempts if a.status != "in_progress"
    ][:6]

    # 4. Bookmarks & Revision Due (from spaced repetition records, NOT bookmarks alone)
    bookmarks_count = db.scalar(select(func.count(Bookmark.id)).where(Bookmark.user_id == uid)) or 0
    overdue_due = int(_safe_scalar(
        db,
        "SELECT COUNT(*) FROM spaced_repetition_cards WHERE user_id = :u AND next_review_at < DATE_TRUNC('day', NOW())",
        {"u": uid},
        0,
    ))
    today_due = int(_safe_scalar(
        db,
        "SELECT COUNT(*) FROM spaced_repetition_cards WHERE user_id = :u AND next_review_at >= DATE_TRUNC('day', NOW()) AND next_review_at < DATE_TRUNC('day', NOW()) + INTERVAL '1 day'",
        {"u": uid},
        0,
    ))
    revision_due_total = overdue_due + today_due

    # 5. Published MCQs & Category -> Topic -> Subtopic Hierarchy
    categories = db.scalars(select(Category).order_by(Category.display_order.asc(), Category.name.asc())).all()
    cat_name_map = {c.id: c.name for c in categories}
    pub_mcqs = db.scalars(select(MCQ).where(_is_pub_filter())).all()
    mcq_map = {str(m.id): m for m in pub_mcqs}

    # Build hierarchy & topic stats using first-attempt accuracy
    cat_tree: dict[str, dict] = {}
    for c in categories:
        cat_tree[c.id] = {
            "category_id": c.id,
            "category_name": c.name,
            "total_mcqs": 0,
            "attempted_mcqs": 0,
            "unattempted_mcqs": 0,
            "first_correct": 0,
            "first_accuracy": 0.0,
            "progress_percent": 0.0,
            "topics": {},
        }

    topic_perf: dict[tuple[str, str], dict] = {}
    for m in pub_mcqs:
        cid = m.category_id
        if cid not in cat_tree:
            continue
        t_name = (getattr(m, "topic", None) or m.subtopic or "Core Concepts").strip() or "Core Concepts"
        s_name = (m.subtopic or "General").strip() or "General"
        cnode = cat_tree[cid]
        cnode["total_mcqs"] += 1

        tnode = cnode["topics"].setdefault(t_name, {
            "topic_name": t_name, "total_mcqs": 0, "attempted_mcqs": 0,
            "unattempted_mcqs": 0, "first_correct": 0, "first_accuracy": 0.0,
            "progress_percent": 0.0, "is_weak": False, "subtopics": {}
        })
        tnode["total_mcqs"] += 1

        snode = tnode["subtopics"].setdefault(s_name, {
            "subtopic_name": s_name, "total_mcqs": 0, "attempted_mcqs": 0,
            "unattempted_mcqs": 0, "first_correct": 0, "first_accuracy": 0.0
        })
        snode["total_mcqs"] += 1

        fa = first_attempt_map.get(str(m.id))
        if fa:
            cnode["attempted_mcqs"] += 1
            tnode["attempted_mcqs"] += 1
            snode["attempted_mcqs"] += 1
            if fa.is_correct:
                cnode["first_correct"] += 1
                tnode["first_correct"] += 1
                snode["first_correct"] += 1

    weak_areas = []
    hierarchy = []
    for c in categories:
        cnode = cat_tree[c.id]
        cnode["unattempted_mcqs"] = max(0, cnode["total_mcqs"] - cnode["attempted_mcqs"])
        cnode["first_accuracy"] = round((cnode["first_correct"] / cnode["attempted_mcqs"]) * 100, 1) if cnode["attempted_mcqs"] else 0.0
        cnode["progress_percent"] = round((cnode["attempted_mcqs"] / cnode["total_mcqs"]) * 100, 1) if cnode["total_mcqs"] else 0.0
        topics_list = []
        for tnode in cnode["topics"].values():
            tnode["unattempted_mcqs"] = max(0, tnode["total_mcqs"] - tnode["attempted_mcqs"])
            tnode["first_accuracy"] = round((tnode["first_correct"] / tnode["attempted_mcqs"]) * 100, 1) if tnode["attempted_mcqs"] else 0.0
            tnode["progress_percent"] = round((tnode["attempted_mcqs"] / tnode["total_mcqs"]) * 100, 1) if tnode["total_mcqs"] else 0.0
            # Minimum attempt threshold of 2 before labeling a topic weak
            tnode["is_weak"] = tnode["attempted_mcqs"] >= 2 and tnode["first_accuracy"] < 65.0
            if tnode["is_weak"]:
                weak_areas.append({
                    "category_id": c.id,
                    "category_name": c.name,
                    "topic_name": tnode["topic_name"],
                    "attempted": tnode["attempted_mcqs"],
                    "incorrect": tnode["attempted_mcqs"] - tnode["first_correct"],
                    "accuracy": tnode["first_accuracy"],
                })
            subs_list = []
            for snode in tnode["subtopics"].values():
                snode["unattempted_mcqs"] = max(0, snode["total_mcqs"] - snode["attempted_mcqs"])
                snode["first_accuracy"] = round((snode["first_correct"] / snode["attempted_mcqs"]) * 100, 1) if snode["attempted_mcqs"] else 0.0
                subs_list.append(snode)
            tnode["subtopics"] = subs_list
            topics_list.append(tnode)
        cnode["topics"] = topics_list
        hierarchy.append(cnode)

    weak_areas.sort(key=lambda x: (x["accuracy"], -x["incorrect"]))

    # 6. Recently Attempted MCQs (latest 8 with first-attempt flag)
    seen_first = set()
    chronological_flags = {}
    for r in ans_rows:
        mid = str(r.mcq_id)
        chronological_flags[r.id] = mid not in seen_first
        seen_first.add(mid)

    recent_mcqs = []
    for r in reversed(ans_rows[-8:]):
        m = mcq_map.get(str(r.mcq_id))
        if not m:
            continue
        recent_mcqs.append({
            "mcq_id": str(m.id),
            "question_preview": (m.question_text or "")[:110],
            "category_name": cat_name_map.get(m.category_id, "Orthopaedics"),
            "topic": m.subtopic or "Core Concepts",
            "answered_at": r.answered_at.isoformat() if r.answered_at else None,
            "is_correct": bool(r.is_correct),
            "is_first_attempt": chronological_flags.get(r.id, True),
        })

    # 7. Deterministic Daily Orthopaedic Challenge (3 MCQs keyed by user + local_date)
    daily_challenge = None
    if pub_mcqs:
        ordered_mcqs = sorted(pub_mcqs, key=lambda x: str(x.id))
        seed = int(hashlib.sha256(f"{uid}:{today_str}".encode()).hexdigest(), 16)
        count = min(3, len(ordered_mcqs))
        picks = [ordered_mcqs[(seed + i * 7) % len(ordered_mcqs)] for i in range(count)]
        pick_ids = [str(p.id) for p in picks]
        done_today = sum(1 for pid in pick_ids if pid in today_unique_mcqs)
        score_today = sum(1 for pid in pick_ids if pid in today_unique_mcqs and first_attempt_map.get(pid) and first_attempt_map[pid].is_correct)
        daily_challenge = {
            "date": today_str,
            "title": f"Daily Orthopaedic Challenge ({today_str})",
            "question_count": count,
            "difficulty": "Mixed Board Level",
            "completed_count": done_today,
            "score": score_today,
            "is_completed": done_today >= count,
            "mcq_ids": pick_ids,
        }

    # 8. Personalized Study Recommendations from real user records
    recs = []
    if weak_areas:
        w = weak_areas[0]
        recs.append({"label": f"Revise weak topic: {w['topic_name']} ({w['accuracy']}% accuracy)", "action": "practice_category", "category_id": w["category_id"]})
    if revision_due_total > 0:
        recs.append({"label": f"Complete {revision_due_total} due spaced-repetition card(s)", "action": "open_learn"})
    if any(not r["is_correct"] for r in recent_mcqs):
        recs.append({"label": "Review previously incorrect questions", "action": "practice_incorrect"})
    if len(completed_mocks) == 0:
        recs.append({"label": "Attempt your first timed Mock Examination", "action": "open_exam"})
    if not recs:
        recs.append({"label": "Start a focused 15-MCQ Orthopaedic practice block", "action": "open_practice"})

    last_cat_id = mcq_map[str(ans_rows[-1].mcq_id)].category_id if ans_rows and str(ans_rows[-1].mcq_id) in mcq_map else None

    return {
        "local_date": today_str,
        "daily_target": {
            "target": daily_target,
            "completed": completed_today,
            "remaining": remaining_today,
            "percent": min(100, round((completed_today / daily_target) * 100)) if daily_target else 0,
        },
        "continue_learning": {
            "in_progress_attempt_id": in_progress.id if in_progress else None,
            "in_progress_title": (in_progress.title or "Active Session") if in_progress else None,
            "in_progress_mode": in_progress.mode if in_progress else None,
            "last_category_id": last_cat_id,
            "last_category_name": cat_name_map.get(last_cat_id) if last_cat_id else None,
        },
        "revision_due": {"total": revision_due_total, "overdue": overdue_due, "due_today": today_due},
        "weak_areas": weak_areas[:5],
        "daily_challenge": daily_challenge,
        "recent_exams": recent_exams,
        "recent_mcqs": recent_mcqs,
        "recommendations": recs[:4],
        "statistics": {
            "total_attempts": total_attempts,
            "unique_mcqs_attempted": unique_attempted,
            "first_attempt_accuracy": first_accuracy,
            "overall_accuracy": overall_accuracy,
            "mock_exams_completed": len(completed_mocks),
            "average_exam_score": avg_exam_score,
            "saved_bookmarks": bookmarks_count,
            "revision_questions_due": revision_due_total,
        },
        "category_hierarchy": hierarchy,
    }
