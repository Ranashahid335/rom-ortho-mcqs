from __future__ import annotations
import hashlib
from datetime import date, datetime, timezone
from typing import Any, Optional
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import entities as ent
from app.models.entities import Bookmark, Category, ExamAnswer, ExamAttempt, MCQ, McqStatus, PracticeRecord, User
from app.utils.deps import get_current_user

router = APIRouter(prefix="/api/dashboard", tags=["Increment 1 Premium Dashboard"])

class DailyTargetIn(BaseModel):
    daily_target: int = Field(..., ge=5, le=200)

def _is_pub_filter():
    return or_(
        MCQ.publication_status.is_(None),
        func.lower(MCQ.publication_status) == "published",
        MCQ.status == McqStatus.PUBLISHED,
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
def set_daily_target(payload: DailyTargetIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    uid = str(user.id)
    try:
        db.execute(
            text("INSERT INTO user_preferences (user_id, daily_mcq_target) VALUES (:u, :t) ON CONFLICT (user_id) DO UPDATE SET daily_mcq_target = :t"),
            {"u": uid, "t": payload.daily_target},
        )
        db.commit()
    except Exception:
        db.rollback()
    return {"daily_target": payload.daily_target}


@router.post("/revision-queue/{mcq_id}")
def add_to_revision_queue(mcq_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    from app.models.learning import UserMcqSpacedRepetition
    uid = str(user.id)
    from datetime import timedelta
    updated_at = datetime.now(timezone.utc)
    next_review_at = updated_at - timedelta(minutes=1)
    row = db.scalars(
        select(UserMcqSpacedRepetition).where(
            UserMcqSpacedRepetition.user_id == uid,
            UserMcqSpacedRepetition.mcq_id == mcq_id,
        )
    ).first()
    if row:
        row.next_review_at = next_review_at
        row.updated_at = updated_at
        row.is_difficult = True
    else:
        row = UserMcqSpacedRepetition(
            user_id=uid,
            mcq_id=mcq_id,
            mastery_level="learning",
            confidence="uncertain",
            is_difficult=True,
            repetitions=0,
            incorrect_count=1,
            correct_count=0,
            interval_days=0,
            ease_factor=2.5,
            next_review_at=next_review_at,
            updated_at=updated_at,
        )
        db.add(row)
    db.commit()
    return {"queued": True, "mcq_id": mcq_id}


@router.delete("/revision-queue/{mcq_id}")
def remove_from_revision_queue(
    mcq_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    from app.models.learning import UserMcqSpacedRepetition

    row = db.scalars(
        select(UserMcqSpacedRepetition).where(
            UserMcqSpacedRepetition.user_id == str(user.id),
            UserMcqSpacedRepetition.mcq_id == mcq_id,
        )
    ).first()
    if row:
        db.delete(row)
        db.commit()
    return {"queued": False, "mcq_id": mcq_id, "in_revision": False}


@router.get("/summary")
def get_premium_dashboard(
    local_date: Optional[str] = Query(None),
    tz_offset_minutes: int = Query(0),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    uid = str(user.id)
    today_str = local_date or datetime.now(timezone.utc).date().isoformat()
    try:
        date.fromisoformat(today_str)
    except ValueError:
        today_str = datetime.now(timezone.utc).date().isoformat()

    # Merge Practice Mode answers + Exam Mode answers chronologically
    events: list[dict] = []
    for pr in db.scalars(select(PracticeRecord).where(PracticeRecord.user_id == uid)).all():
        events.append({
            "id": f"p-{pr.id}",
            "mcq_id": str(pr.mcq_id),
            "is_correct": bool(pr.is_correct),
            "ts": getattr(pr, "answered_at", None) or getattr(pr, "created_at", None),
        })

    exam_ans = db.execute(
        select(ExamAnswer.id, ExamAnswer.mcq_id, ExamAnswer.is_correct, ExamAnswer.answered_at)
        .join(ExamAttempt, ExamAttempt.id == ExamAnswer.attempt_id)
        .where(ExamAttempt.user_id == uid, ExamAnswer.selected_option.is_not(None))
    ).all()
    for a in exam_ans:
        events.append({"id": f"e-{a.id}", "mcq_id": str(a.mcq_id), "is_correct": bool(a.is_correct), "ts": a.answered_at})

    events.sort(key=lambda x: (x["ts"].replace(tzinfo=timezone.utc) if isinstance(x["ts"], datetime) and not x["ts"].tzinfo else (x["ts"] or datetime.min.replace(tzinfo=timezone.utc)), x["id"]))

    total_attempts = len(events)
    overall_correct = sum(1 for e in events if e["is_correct"])
    first_map: dict[str, dict] = {}
    today_unique: set[str] = set()

    for e in events:
        mid = e["mcq_id"]
        e["is_first"] = mid not in first_map
        if e["is_first"]:
            first_map[mid] = e
        ts = e["ts"]
        if isinstance(ts, datetime):
            dt = ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)
            local_dt = datetime.fromtimestamp(dt.timestamp() - tz_offset_minutes * 60, tz=timezone.utc)
            if local_dt.date().isoformat() == today_str:
                today_unique.add(mid)

    unique_attempted = len(first_map)
    first_correct = sum(1 for e in first_map.values() if e["is_correct"])
    first_acc = round((first_correct / unique_attempted) * 100, 1) if unique_attempted else 0.0
    overall_acc = round((overall_correct / total_attempts) * 100, 1) if total_attempts else 0.0

    daily_target = int(_safe_scalar(db, "SELECT daily_mcq_target FROM user_preferences WHERE user_id = :u", {"u": uid}, 20) or 20)
    completed_today = len(today_unique)
    remaining_today = max(0, daily_target - completed_today)

    attempts = db.scalars(select(ExamAttempt).where(ExamAttempt.user_id == uid).order_by(ExamAttempt.started_at.desc())).all()
    completed_mocks = [a for a in attempts if a.mode == "mock" and a.status in ("submitted", "expired", "completed")]
    avg_exam = round(sum(float(a.score_percent or 0) for a in completed_mocks) / len(completed_mocks), 1) if completed_mocks else 0.0
    in_prog = next((a for a in attempts if a.status == "in_progress"), None)
    recent_exams = [
        {
            "id": a.id, "title": a.title or ("Mock Exam" if a.mode == "mock" else "Practice Session"),
            "mode": a.mode, "date": (a.submitted_at or a.started_at).isoformat() if (a.submitted_at or a.started_at) else None,
            "total_questions": a.total_questions, "score": a.total_score,
            "percentage": round(float(a.score_percent or 0), 1), "status": a.status,
        }
        for a in attempts if a.status != "in_progress"
    ][:6]

    bookmarks_count = db.scalar(select(func.count(Bookmark.id)).where(Bookmark.user_id == uid)) or 0
    overdue_due = int(_safe_scalar(db, "SELECT COUNT(*) FROM user_mcq_spaced_repetition WHERE user_id = :u AND next_review_at < DATE_TRUNC('day', NOW())", {"u": uid}, 0))
    today_due = int(_safe_scalar(db, "SELECT COUNT(*) FROM user_mcq_spaced_repetition WHERE user_id = :u AND next_review_at >= DATE_TRUNC('day', NOW()) AND next_review_at < DATE_TRUNC('day', NOW()) + INTERVAL '1 day'", {"u": uid}, 0))
    rev_total = overdue_due + today_due

    categories = db.scalars(select(Category).order_by(Category.display_order.asc(), Category.name.asc())).all()
    cat_names = {c.id: c.name for c in categories}
    pub_mcqs = db.scalars(select(MCQ).where(_is_pub_filter())).all()
    mcq_map = {str(m.id): m for m in pub_mcqs}

    cat_tree = {
        c.id: {"category_id": c.id, "category_name": c.name, "total_mcqs": 0, "attempted_mcqs": 0, "unattempted_mcqs": 0, "first_correct": 0, "first_accuracy": 0.0, "progress_percent": 0.0, "topics": {}}
        for c in categories
    }
    for m in pub_mcqs:
        cnode = cat_tree.get(m.category_id)
        if not cnode:
            continue
        t_name = (m.subtopic or "Core Concepts").strip() or "Core Concepts"
        cnode["total_mcqs"] += 1
        tnode = cnode["topics"].setdefault(t_name, {"topic_name": t_name, "total_mcqs": 0, "attempted_mcqs": 0, "unattempted_mcqs": 0, "first_correct": 0, "first_accuracy": 0.0, "progress_percent": 0.0, "is_weak": False, "subtopics": []})
        tnode["total_mcqs"] += 1
        fa = first_map.get(str(m.id))
        if fa:
            cnode["attempted_mcqs"] += 1
            tnode["attempted_mcqs"] += 1
            if fa["is_correct"]:
                cnode["first_correct"] += 1
                tnode["first_correct"] += 1

    weak_areas, hierarchy = [], []
    for c in categories:
        cn = cat_tree[c.id]
        cn["unattempted_mcqs"] = max(0, cn["total_mcqs"] - cn["attempted_mcqs"])
        cn["first_accuracy"] = round((cn["first_correct"] / cn["attempted_mcqs"]) * 100, 1) if cn["attempted_mcqs"] else 0.0
        cn["progress_percent"] = round((cn["attempted_mcqs"] / cn["total_mcqs"]) * 100, 1) if cn["total_mcqs"] else 0.0
        tlist = []
        for tn in cn["topics"].values():
            tn["unattempted_mcqs"] = max(0, tn["total_mcqs"] - tn["attempted_mcqs"])
            tn["first_accuracy"] = round((tn["first_correct"] / tn["attempted_mcqs"]) * 100, 1) if tn["attempted_mcqs"] else 0.0
            tn["progress_percent"] = round((tn["attempted_mcqs"] / tn["total_mcqs"]) * 100, 1) if tn["total_mcqs"] else 0.0
            tn["is_weak"] = tn["attempted_mcqs"] >= 1 and tn["first_accuracy"] < 65.0
            if tn["is_weak"]:
                weak_areas.append({"category_id": c.id, "category_name": c.name, "topic_name": tn["topic_name"], "attempted": tn["attempted_mcqs"], "incorrect": tn["attempted_mcqs"] - tn["first_correct"], "accuracy": tn["first_accuracy"]})
            tlist.append(tn)
        if cn["attempted_mcqs"] >= 1 and cn["first_accuracy"] < 65.0 and not any(t["is_weak"] for t in tlist):
            weak_areas.append({"category_id": c.id, "category_name": c.name, "topic_name": c.name, "attempted": cn["attempted_mcqs"], "incorrect": cn["attempted_mcqs"] - cn["first_correct"], "accuracy": cn["first_accuracy"]})
        cn["topics"] = tlist
        hierarchy.append(cn)

    recent_mcqs = []
    for e in reversed(events[-8:]):
        m = mcq_map.get(e["mcq_id"])
        if m:
            recent_mcqs.append({"mcq_id": str(m.id), "question_preview": (m.question_text or "")[:105], "category_name": cat_names.get(m.category_id, "Orthopaedics"), "is_correct": e["is_correct"], "is_first_attempt": e["is_first"]})

    daily_challenge = None
    if pub_mcqs:
        ordered = sorted(pub_mcqs, key=lambda x: str(x.id))
        seed = int(hashlib.sha256(f"{uid}:{today_str}".encode()).hexdigest(), 16)
        cnt = min(3, len(ordered))
        picks = [ordered[(seed + i * 7) % len(ordered)] for i in range(cnt)]
        pids = [str(p.id) for p in picks]
        done = sum(1 for pid in pids if pid in today_unique)
        sc = sum(1 for pid in pids if pid in today_unique and first_map.get(pid) and first_map[pid]["is_correct"])
        daily_challenge = {"date": today_str, "title": f"Daily Orthopaedic Challenge ({today_str})", "question_count": cnt, "difficulty": "Board Level", "completed_count": done, "score": sc, "is_completed": done >= cnt, "mcq_ids": pids}

    recs = []
    if weak_areas:
        w = weak_areas[0]
        recs.append({"label": f"Revise weak topic: {w['topic_name']} ({w['accuracy']}%)", "action": "practice_category", "category_id": w["category_id"]})
    if rev_total > 0:
        recs.append({"label": f"Complete {rev_total} due spaced-repetition card(s)", "action": "open_learn"})
    if any(not r["is_correct"] for r in recent_mcqs):
        recs.append({"label": "Review previously incorrect questions", "action": "practice_incorrect"})
    if not completed_mocks:
        recs.append({"label": "Attempt your first timed Mock Examination", "action": "open_exam"})
    if not recs:
        recs.append({"label": "Continue your Orthopaedic MCQ practice block", "action": "open_practice"})

    last_cid = mcq_map[events[-1]["mcq_id"]].category_id if events and events[-1]["mcq_id"] in mcq_map else None
    return {
        "local_date": today_str,
        "daily_target": {"target": daily_target, "completed": completed_today, "remaining": remaining_today, "percent": min(100, round((completed_today / daily_target) * 100)) if daily_target else 0},
        "continue_learning": {"in_progress_attempt_id": in_prog.id if in_prog else None, "in_progress_title": (in_prog.title or "Active Session") if in_prog else None, "in_progress_mode": in_prog.mode if in_prog else None, "last_category_id": last_cid, "last_category_name": cat_names.get(last_cid) if last_cid else None},
        "revision_due": {"total": rev_total, "overdue": overdue_due, "due_today": today_due},
        "weak_areas": weak_areas[:5],
        "daily_challenge": daily_challenge,
        "recent_exams": recent_exams,
        "recent_mcqs": recent_mcqs,
        "recommendations": recs[:4],
        "statistics": {"total_attempts": total_attempts, "unique_mcqs_attempted": unique_attempted, "first_attempt_accuracy": first_acc, "overall_accuracy": overall_acc, "mock_exams_completed": len(completed_mocks), "average_exam_score": avg_exam, "saved_bookmarks": bookmarks_count, "revision_questions_due": rev_total},
        "category_hierarchy": hierarchy,
    }
