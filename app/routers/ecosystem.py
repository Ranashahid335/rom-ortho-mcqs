import csv
import io
import os
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import List, Optional
import httpx
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel
from sqlalchemy import desc, text
from sqlalchemy.orm import Session
from app.database import get_db
from app.models.ecosystem import (
    DiscussionReport, FacultyExam, FacultyExamAssignment, FacultyExamSubmission,
    McqDiscussion, ResidentProfile, StudyGroup, StudyGroupCollection, StudyGroupMember
)
from app.utils.audit import log_audit
from app.utils.deps import UserRole, get_current_user

router = APIRouter(prefix="/api/r5", tags=["R5 Ecosystem & Faculty Exams"])

def _uid(user) -> str:
    return str(getattr(user, "id", None) or user.get("id"))

def _role(user) -> str:
    r = getattr(user, "role", None) or user.get("role", "READER")
    return r.value if hasattr(r, "value") else str(r)

def _is_faculty(user) -> bool:
    return _role(user) in (UserRole.SUPER_ADMIN.value, UserRole.AUTHORIZED_EDITOR.value, "SUPER_ADMIN", "AUTHORIZED_EDITOR")

class ProfileIn(BaseModel):
    display_name: str
    institution: str = ""
    specialty: str = "Orthopaedics"
    training_level: str = "FCPS"
    training_year: int = 1
    leaderboard_opt_in: bool = False

class GroupIn(BaseModel):
    name: str
    description: str = ""
    institution: str = ""

class JoinGroupIn(BaseModel):
    invite_code: str

class ShareCollectionIn(BaseModel):
    collection_id: str

@router.get("/profile")
def get_profile(db: Session = Depends(get_db), user=Depends(get_current_user)):
    uid = _uid(user)
    prof = db.query(ResidentProfile).filter(ResidentProfile.user_id == uid).first()
    if not prof:
        prof = ResidentProfile(user_id=uid, display_name=f"Resident-{uid[:6]}")
        db.add(prof)
        db.commit()
        db.refresh(prof)
    try:
        stats = db.execute(text(
            "SELECT COUNT(*) AS attempts, COALESCE(SUM(score),0) AS pts FROM exam_attempts WHERE user_id = :u"
        ), {"u": uid}).mappings().first()
    except Exception:
        db.rollback()
        stats = {"attempts": 0, "pts": 0}
    return {
        "user_id": prof.user_id, "display_name": prof.display_name, "institution": prof.institution,
        "specialty": prof.specialty, "training_level": prof.training_level, "training_year": prof.training_year,
        "avatar_url": prof.avatar_url, "leaderboard_opt_in": prof.leaderboard_opt_in,
        "role": _role(user), "stats": dict(stats or {"attempts": 0, "pts": 0})
    }

@router.put("/profile")
def update_profile(payload: ProfileIn, db: Session = Depends(get_db), user=Depends(get_current_user)):
    uid = _uid(user)
    prof = db.query(ResidentProfile).filter(ResidentProfile.user_id == uid).first()
    if not prof:
        prof = ResidentProfile(user_id=uid)
        db.add(prof)
    for k, v in payload.model_dump().items():
        setattr(prof, k, v)
    db.commit()
    return {"status": "updated"}

@router.post("/profile/avatar")
async def upload_avatar(file: UploadFile = File(...), db: Session = Depends(get_db), user=Depends(get_current_user)):
    uid = _uid(user)
    supa_url = os.getenv("SUPABASE_URL", "").rstrip("/")
    supa_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY") or os.getenv("SUPABASE_KEY", "")
    if not supa_url or not supa_key:
        raise HTTPException(500, "Supabase Storage not configured")
    ext = (file.filename or "avatar.png").split(".")[-1][:5]
    path = f"avatars/{uid}_{uuid.uuid4().hex[:8]}.{ext}"
    content = await file.read()
    async with httpx.AsyncClient() as client:
        res = await client.post(
            f"{supa_url}/storage/v1/object/mcq-images/{path}",
            content=content,
            headers={"Authorization": f"Bearer {supa_key}", "Content-Type": file.content_type or "image/png", "x-upsert": "true"}
        )
        if res.status_code >= 300:
            raise HTTPException(400, f"Storage upload failed: {res.text}")
    public_url = f"{supa_url}/storage/v1/object/public/mcq-images/{path}"
    prof = db.query(ResidentProfile).filter(ResidentProfile.user_id == uid).first()
    if not prof:
        prof = ResidentProfile(user_id=uid, display_name=f"Resident-{uid[:6]}")
        db.add(prof)
    prof.avatar_url = public_url
    db.commit()
    return {"avatar_url": public_url}

@router.get("/groups")
def list_groups(db: Session = Depends(get_db), user=Depends(get_current_user)):
    uid = _uid(user)
    rows = db.execute(text("""
        SELECT g.*, m.role AS my_role, m.status AS my_status,
               (SELECT COUNT(*) FROM study_group_members sm WHERE sm.group_id = g.id AND sm.status='APPROVED') AS member_count
        FROM study_groups g
        LEFT JOIN study_group_members m ON m.group_id = g.id AND m.user_id = :u
        WHERE g.is_active = TRUE AND (m.user_id IS NOT NULL OR :fac = TRUE)
        ORDER BY g.created_at DESC
    """), {"u": uid, "fac": _is_faculty(user)}).mappings().all()
    return [dict(r) for r in rows]

@router.post("/groups")
def create_group(payload: GroupIn, db: Session = Depends(get_db), user=Depends(get_current_user)):
    uid = _uid(user)
    grp = StudyGroup(
        name=payload.name, description=payload.description, institution=payload.institution,
        invite_code=secrets.token_hex(4).upper(), created_by=uid
    )
    db.add(grp)
    db.flush()
    db.add(StudyGroupMember(group_id=grp.id, user_id=uid, role="OWNER", status="APPROVED"))
    db.commit()
    return {"id": grp.id, "invite_code": grp.invite_code}

@router.post("/groups/join")
def join_group(payload: JoinGroupIn, db: Session = Depends(get_db), user=Depends(get_current_user)):
    uid = _uid(user)
    grp = db.query(StudyGroup).filter(StudyGroup.invite_code == payload.invite_code.strip().upper(), StudyGroup.is_active == True).first()
    if not grp:
        raise HTTPException(404, "Invalid invite code")
    existing = db.query(StudyGroupMember).filter_by(group_id=grp.id, user_id=uid).first()
    if existing:
        return {"status": existing.status, "group_id": grp.id}
    db.add(StudyGroupMember(group_id=grp.id, user_id=uid, role="MEMBER", status="PENDING"))
    db.commit()
    return {"status": "PENDING", "group_id": grp.id}

@router.get("/groups/{group_id}")
def group_detail(group_id: str, db: Session = Depends(get_db), user=Depends(get_current_user)):
    uid = _uid(user)
    grp = db.query(StudyGroup).filter_by(id=group_id).first()
    if not grp:
        raise HTTPException(404, "Group not found")
    me = db.query(StudyGroupMember).filter_by(group_id=group_id, user_id=uid).first()
    if not _is_faculty(user) and (not me or me.status != "APPROVED"):
        raise HTTPException(403, "Not an approved member")
    members = db.execute(text("""
        SELECT m.id, m.user_id, m.role, m.status, m.joined_at,
               COALESCE(p.display_name, 'Resident') AS display_name, p.training_level, p.institution
        FROM study_group_members m
        LEFT JOIN resident_profiles p ON p.user_id = m.user_id
        WHERE m.group_id = :g ORDER BY m.status DESC, m.joined_at ASC
    """), {"g": group_id}).mappings().all()
    cols = db.execute(text("""
        SELECT gc.id, gc.collection_id, uc.name AS title, gc.shared_by
        FROM study_group_collections gc
        LEFT JOIN user_collections uc ON uc.id = gc.collection_id
        WHERE gc.group_id = :g
    """), {"g": group_id}).mappings().all()
    return {
        "group": {"id": grp.id, "name": grp.name, "description": grp.description, "invite_code": grp.invite_code},
        "my_role": me.role if me else "FACULTY",
        "members": [dict(m) for m in members],
        "collections": [dict(c) for c in cols]
    }

@router.post("/groups/{group_id}/members/{member_id}/{action}")
def manage_member(group_id: str, member_id: str, action: str, db: Session = Depends(get_db), user=Depends(get_current_user)):
    uid = _uid(user)
    me = db.query(StudyGroupMember).filter_by(group_id=group_id, user_id=uid, status="APPROVED").first()
    if not _is_faculty(user) and (not me or me.role not in ("OWNER", "MODERATOR")):
        raise HTTPException(403, "Insufficient permissions")
    target = db.query(StudyGroupMember).filter_by(id=member_id, group_id=group_id).first()
    if not target:
        raise HTTPException(404, "Member not found")
    if action == "approve":
        target.status = "APPROVED"
    elif action == "remove":
        if target.role == "OWNER" and not _is_faculty(user):
            raise HTTPException(403, "Cannot remove group owner")
        db.delete(target)
    else:
        raise HTTPException(400, "Invalid action")
    db.commit()
    return {"status": "ok"}

@router.post("/groups/{group_id}/collections")
def share_collection(group_id: str, payload: ShareCollectionIn, db: Session = Depends(get_db), user=Depends(get_current_user)):
    uid = _uid(user)
    me = db.query(StudyGroupMember).filter_by(group_id=group_id, user_id=uid, status="APPROVED").first()
    if not me and not _is_faculty(user):
        raise HTTPException(403, "Not authorized")
    exists = db.query(StudyGroupCollection).filter_by(group_id=group_id, collection_id=payload.collection_id).first()
    if not exists:
        db.add(StudyGroupCollection(group_id=group_id, collection_id=payload.collection_id, shared_by=uid))
        db.commit()
    return {"status": "shared"}

class FacultyExamIn(BaseModel):
    title: str
    description: str = ""
    duration_minutes: int = 60
    starts_at: datetime
    ends_at: datetime
    mcq_ids: List[str]
    user_ids: List[str] = []
    group_ids: List[str] = []

class ExamSubmitIn(BaseModel):
    answers: dict

class DiscussionIn(BaseModel):
    body: str
    parent_id: Optional[str] = None
    reference_citation: str = ""

class ReportIn(BaseModel):
    reason: str

@router.post("/faculty-exams")
def create_faculty_exam(payload: FacultyExamIn, db: Session = Depends(get_db), user=Depends(get_current_user)):
    if not _is_faculty(user):
        raise HTTPException(403, "Faculty/Editor role required")
    if not payload.mcq_ids:
        raise HTTPException(400, "Select at least one MCQ")
    exam = FacultyExam(
        title=payload.title, description=payload.description, created_by=_uid(user),
        duration_minutes=payload.duration_minutes, starts_at=payload.starts_at,
        ends_at=payload.ends_at, mcq_ids=payload.mcq_ids
    )
    db.add(exam)
    db.flush()
    for u in set(payload.user_ids):
        db.add(FacultyExamAssignment(exam_id=exam.id, target_type="USER", target_id=u))
    for g in set(payload.group_ids):
        db.add(FacultyExamAssignment(exam_id=exam.id, target_type="GROUP", target_id=g))
    db.commit()
    log_audit(db, action="faculty_exam_published", actor=user, target_type="faculty_exam", target_id=exam.id, details={"title": exam.title})
    return {"id": exam.id}

@router.get("/faculty-exams")
def list_faculty_exams(db: Session = Depends(get_db), user=Depends(get_current_user)):
    uid = _uid(user)
    if _is_faculty(user):
        rows = db.execute(text("""
            SELECT e.*,
              (SELECT COUNT(*) FROM faculty_exam_submissions s WHERE s.exam_id=e.id AND s.status='IN_PROGRESS') AS active_count,
              (SELECT COUNT(*) FROM faculty_exam_submissions s WHERE s.exam_id=e.id AND s.status='SUBMITTED') AS completed_count
            FROM faculty_exams e ORDER BY e.starts_at DESC
        """)).mappings().all()
        return [dict(r) for r in rows]
    rows = db.execute(text("""
        SELECT DISTINCT e.*, s.status AS submission_status, s.score, s.total_questions
        FROM faculty_exams e
        JOIN faculty_exam_assignments a ON a.exam_id = e.id
        LEFT JOIN study_group_members gm ON a.target_type='GROUP' AND gm.group_id=a.target_id AND gm.user_id=:u AND gm.status='APPROVED'
        LEFT JOIN faculty_exam_submissions s ON s.exam_id=e.id AND s.user_id=:u
        WHERE e.is_published = TRUE AND ((a.target_type='USER' AND a.target_id=:u) OR gm.user_id IS NOT NULL)
        ORDER BY e.starts_at DESC
    """), {"u": uid}).mappings().all()
    return [dict(r) for r in rows]

@router.post("/faculty-exams/{exam_id}/start")
def start_faculty_exam(exam_id: str, db: Session = Depends(get_db), user=Depends(get_current_user)):
    uid = _uid(user)
    exam = db.query(FacultyExam).filter_by(id=exam_id).first()
    if not exam:
        raise HTTPException(404, "Exam not found")
    now = datetime.now(timezone.utc)
    if not _is_faculty(user) and (now < exam.starts_at or now > exam.ends_at):
        raise HTTPException(403, "Exam is outside its scheduled availability window")
    sub = db.query(FacultyExamSubmission).filter_by(exam_id=exam_id, user_id=uid).first()
    if sub and sub.status == "SUBMITTED":
        raise HTTPException(400, "Exam already submitted")
    if not sub:
        sub = FacultyExamSubmission(exam_id=exam_id, user_id=uid, total_questions=len(exam.mcq_ids))
        db.add(sub)
        db.commit()
    mcqs = db.execute(text("SELECT id, question_text AS question, options, question_image_url AS image_url FROM mcqs WHERE id = ANY(:ids)"), {"ids": exam.mcq_ids}).mappings().all()
    return {"exam": {"id": exam.id, "title": exam.title, "duration_minutes": exam.duration_minutes}, "mcqs": [dict(m) for m in mcqs]}

@router.post("/faculty-exams/{exam_id}/submit")
def submit_faculty_exam(exam_id: str, payload: ExamSubmitIn, db: Session = Depends(get_db), user=Depends(get_current_user)):
    uid = _uid(user)
    exam = db.query(FacultyExam).filter_by(id=exam_id).first()
    sub = db.query(FacultyExamSubmission).filter_by(exam_id=exam_id, user_id=uid).first()
    if not exam or not sub:
        raise HTTPException(404, "Active attempt not found")
    rows = db.execute(text("SELECT id, correct_option FROM mcqs WHERE id = ANY(:ids)"), {"ids": exam.mcq_ids}).mappings().all()
    key = {str(r["id"]): str(r["correct_option"]) for r in rows}
    score = sum(1 for qid, ans in payload.answers.items() if str(ans) == key.get(str(qid)))
    sub.answers = payload.answers
    sub.score = score
    sub.total_questions = len(exam.mcq_ids)
    sub.status = "SUBMITTED"
    sub.submitted_at = datetime.now(timezone.utc)
    db.commit()
    return {"score": score, "total_questions": sub.total_questions}

@router.get("/faculty-exams/{exam_id}/monitor")
def monitor_faculty_exam(exam_id: str, db: Session = Depends(get_db), user=Depends(get_current_user)):
    if not _is_faculty(user):
        raise HTTPException(403, "Faculty role required")
    rows = db.execute(text("""
        SELECT s.*, COALESCE(p.display_name, 'Resident') AS display_name, p.institution, p.training_level
        FROM faculty_exam_submissions s
        LEFT JOIN resident_profiles p ON p.user_id = s.user_id
        WHERE s.exam_id = :e ORDER BY s.score DESC, s.submitted_at ASC
    """), {"e": exam_id}).mappings().all()
    return [dict(r) for r in rows]

@router.get("/faculty-exams/{exam_id}/export")
def export_faculty_exam(exam_id: str, fmt: str = Query("csv"), db: Session = Depends(get_db), user=Depends(get_current_user)):
    if not _is_faculty(user):
        raise HTTPException(403, "Faculty role required")
    exam = db.query(FacultyExam).filter_by(id=exam_id).first()
    if not exam:
        raise HTTPException(404, "Exam not found")
    rows = db.execute(text("""
        SELECT COALESCE(p.display_name, s.user_id) AS resident, COALESCE(p.institution,'') AS institution,
               COALESCE(p.training_level,'') AS level, s.status, s.score, s.total_questions, s.submitted_at
        FROM faculty_exam_submissions s LEFT JOIN resident_profiles p ON p.user_id = s.user_id
        WHERE s.exam_id = :e ORDER BY s.score DESC
    """), {"e": exam_id}).mappings().all()
    if fmt == "pdf":
        lines = [f"Faculty Exam Report: {exam.title}", "-" * 50]
        for r in rows:
            lines.append(f"{r['resident']} ({r['level']} - {r['institution']}): {r['score']}/{r['total_questions']} [{r['status']}]")
        text_body = "\n".join(lines).replace("(", "[").replace(")", "]")
        pdf = (
            b"%PDF-1.4\n1 0 obj<< /Type /Catalog /Pages 2 0 R >>endobj\n"
            b"2 0 obj<< /Type /Pages /Kids [3 0 R] /Count 1 >>endobj\n"
            b"3 0 obj<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>endobj\n"
            + f"4 0 obj<< /Length {len(text_body)+60} >>stream\nBT /F1 10 Tf 40 740 Td 14 TL ({text_body}) Tj ET\nendstream\nendobj\n".encode("latin-1", "ignore")
            + b"5 0 obj<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>endobj\nxref\n0 6\n0000000000 65535 f \n0000000009 00000 n \n0000000058 00000 n \n0000000115 00000 n \n0000000241 00000 n \n0000000400 00000 n \ntrailer<< /Size 6 /Root 1 0 R >>\nstartxref\n470\n%%EOF"
        )
        return Response(content=pdf, media_type="application/pdf", headers={"Content-Disposition": f"attachment; filename=exam_{exam_id[:8]}.pdf"})
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Resident", "Institution", "Level", "Status", "Score", "Total", "Submitted At"])
    for r in rows:
        writer.writerow([r["resident"], r["institution"], r["level"], r["status"], r["score"], r["total_questions"], r["submitted_at"]])
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv", headers={"Content-Disposition": f"attachment; filename=exam_{exam_id[:8]}.csv"})

@router.get("/mcqs/{mcq_id}/discussions")
def get_discussions(mcq_id: str, db: Session = Depends(get_db), user=Depends(get_current_user)):
    rows = db.query(McqDiscussion).filter(McqDiscussion.mcq_id == mcq_id, McqDiscussion.is_hidden == False).order_by(desc(McqDiscussion.is_pinned), McqDiscussion.created_at).all()
    return [{"id": r.id, "parent_id": r.parent_id, "user_id": r.user_id, "author_name": r.author_name, "body": r.body, "reference_citation": r.reference_citation, "is_pinned": r.is_pinned, "created_at": r.created_at} for r in rows]

@router.post("/mcqs/{mcq_id}/discussions")
def post_discussion(mcq_id: str, payload: DiscussionIn, db: Session = Depends(get_db), user=Depends(get_current_user)):
    uid = _uid(user)
    prof = db.query(ResidentProfile).filter_by(user_id=uid).first()
    name = prof.display_name if prof and prof.display_name else f"Resident-{uid[:6]}"
    item = McqDiscussion(mcq_id=mcq_id, parent_id=payload.parent_id, user_id=uid, author_name=name, body=payload.body, reference_citation=payload.reference_citation)
    db.add(item)
    db.commit()
    return {"id": item.id}

@router.post("/discussions/{disc_id}/report")
def report_discussion(disc_id: str, payload: ReportIn, db: Session = Depends(get_db), user=Depends(get_current_user)):
    db.add(DiscussionReport(discussion_id=disc_id, reported_by=_uid(user), reason=payload.reason))
    db.commit()
    return {"status": "reported"}

@router.post("/discussions/{disc_id}/moderate/{action}")
def moderate_discussion(disc_id: str, action: str, db: Session = Depends(get_db), user=Depends(get_current_user)):
    if not _is_faculty(user):
        raise HTTPException(403, "Moderator role required")
    item = db.query(McqDiscussion).filter_by(id=disc_id).first()
    if not item:
        raise HTTPException(404, "Comment not found")
    if action == "hide":
        item.is_hidden = True
    elif action == "pin":
        item.is_pinned = not item.is_pinned
    db.commit()
    return {"status": "moderated"}

@router.get("/leaderboard")
def get_leaderboard(period: str = Query("weekly"), db: Session = Depends(get_db), user=Depends(get_current_user)):
    days = 7 if period == "weekly" else 30
    since = datetime.now(timezone.utc) - timedelta(days=days)
    rows = db.execute(text("""
        SELECT p.user_id, p.display_name, p.institution, p.training_level, p.avatar_url,
               COUNT(ea.id) AS exams_taken, COALESCE(SUM(ea.score), 0) AS total_score
        FROM resident_profiles p
        LEFT JOIN exam_attempts ea ON ea.user_id = p.user_id AND ea.created_at >= :since
        WHERE p.leaderboard_opt_in = TRUE
        GROUP BY p.user_id, p.display_name, p.institution, p.training_level, p.avatar_url
        ORDER BY total_score DESC, exams_taken DESC LIMIT 25
    """), {"since": since}).mappings().all()
    return [dict(r) for r in rows]

@router.post("/groups/{group_id}/practice/{collection_id}")
def start_group_practice(group_id: str, collection_id: str, db: Session = Depends(get_db), user=Depends(get_current_user)):
    uid = _uid(user)
    me = db.query(StudyGroupMember).filter_by(group_id=group_id, user_id=uid, status="APPROVED").first()
    if not me and not _is_faculty(user):
        raise HTTPException(403, "Approved group membership required")
    shared = db.query(StudyGroupCollection).filter_by(group_id=group_id, collection_id=collection_id).first()
    if not shared:
        raise HTTPException(404, "Collection not shared in this group")
    rows = db.execute(text("""
        SELECT m.id, m.question_text AS question, m.options, m.correct_option, m.explanation, m.question_image_url AS image_url
        FROM user_collection_items uci
        JOIN mcqs m ON m.id = uci.mcq_id
        WHERE uci.collection_id = :c
    """), {"c": collection_id}).mappings().all()
    if not rows:
        raise HTTPException(400, "No MCQs found in this collection")
    return {"collection_id": collection_id, "mcqs": [dict(r) for r in rows]}
