import csv
import io
import secrets
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.database import get_db
from app.models.entities import User, UserRole
from app.models.institutional import CohortMembership, Institution
from app.utils.audit import log_audit
from app.utils.deps import get_current_user, require_editor_or_admin, require_super_admin

router = APIRouter(prefix="/api/r8", tags=["R8 Institutional Admin & Audit Logs"])

class InstitutionIn(BaseModel):
    name: str
    department: str = "Orthopaedics"
    code: Optional[str] = None

class BatchResidentItem(BaseModel):
    email: str
    cohort_label: str = "PGY-1"
    role: str = "READER"

class BatchOnboardIn(BaseModel):
    institution_id: str
    residents: List[BatchResidentItem]

@router.get("/audit-logs")
def list_audit_logs(
    action: Optional[str] = Query(None),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
    _admin: User = Depends(require_super_admin),
):
    sql = "SELECT id, actor_id, COALESCE(actor_email,'') AS actor_email, action, target_type, target_id, details, created_at FROM audit_logs"
    params = {"lim": limit}
    if action:
        sql += " WHERE action ILIKE :act"
        params["act"] = f"%{action.strip()}%"
    sql += " ORDER BY created_at DESC LIMIT :lim"
    rows = db.execute(text(sql), params).mappings().all()
    return [dict(r) for r in rows]

@router.get("/institutions")
def list_institutions(db: Session = Depends(get_db), _user: User = Depends(require_editor_or_admin)):
    rows = db.execute(text("""
        SELECT i.*,
               (SELECT COUNT(*) FROM cohort_memberships cm WHERE cm.institution_id = i.id) AS member_count
        FROM institutions i ORDER BY i.created_at DESC
    """)).mappings().all()
    return [dict(r) for r in rows]

@router.post("/institutions")
def create_institution(
    payload: InstitutionIn,
    db: Session = Depends(get_db),
    admin: User = Depends(require_super_admin),
):
    code = (payload.code or secrets.token_hex(3)).strip().upper()
    inst = Institution(
        name=payload.name.strip(),
        department=payload.department.strip() or "Orthopaedics",
        code=code,
        created_by=str(admin.id),
    )
    db.add(inst)
    db.commit()
    db.refresh(inst)
    log_audit(db, action="institution_created", actor=admin, target_type="institution", target_id=inst.id, details={"name": inst.name, "code": code})
    return {"id": inst.id, "name": inst.name, "department": inst.department, "code": inst.code}

@router.get("/institutions/{institution_id}/members")
def list_cohort_members(
    institution_id: str,
    db: Session = Depends(get_db),
    _editor: User = Depends(require_editor_or_admin),
):
    rows = db.execute(text("""
        SELECT cm.*, COALESCE(u.full_name, u.email, cm.user_email) AS display_name
        FROM cohort_memberships cm
        LEFT JOIN users u ON u.id = cm.user_id
        WHERE cm.institution_id = :iid ORDER BY cm.cohort_label, cm.created_at DESC
    """), {"iid": institution_id}).mappings().all()
    return [dict(r) for r in rows]

@router.post("/institutions/batch-onboard")
def batch_onboard_residents(
    payload: BatchOnboardIn,
    db: Session = Depends(get_db),
    admin: User = Depends(require_super_admin),
):
    inst = db.get(Institution, payload.institution_id)
    if not inst:
        raise HTTPException(404, "Institution not found")
    processed = 0
    for item in payload.residents:
        email = item.email.strip().lower()
        if not email:
            continue
        user = db.query(User).filter(User.email == email).first()
        uid = str(user.id) if user else f"pending-{secrets.token_hex(6)}"
        target_role = item.role.strip().upper()
        if user and target_role in ("READER", "AUTHORIZED_EDITOR") and user.role != UserRole.SUPER_ADMIN:
            user.role = UserRole(target_role.lower()) if hasattr(UserRole, target_role) else user.role
        existing = db.query(CohortMembership).filter_by(institution_id=inst.id, user_email=email).first()
        if existing:
            existing.cohort_label = item.cohort_label
            existing.role = target_role
            if user:
                existing.user_id = uid
        else:
            db.add(CohortMembership(
                institution_id=inst.id, user_id=uid, user_email=email,
                cohort_label=item.cohort_label, role=target_role
            ))
        processed += 1
    db.commit()
    log_audit(db, action="batch_resident_onboard", actor=admin, target_type="institution", target_id=inst.id, details={"count": processed})
    return {"onboarded": processed}

@router.get("/institutions/{institution_id}/analytics-export")
def export_institutional_analytics(
    institution_id: str,
    db: Session = Depends(get_db),
    _editor: User = Depends(require_editor_or_admin),
):
    inst = db.get(Institution, institution_id)
    if not inst:
        raise HTTPException(404, "Institution not found")
    rows = db.execute(text("""
        SELECT cm.user_email, cm.cohort_label, cm.role,
               COUNT(ea.id) AS exams_taken, COALESCE(SUM(ea.score), 0) AS total_score
        FROM cohort_memberships cm
        LEFT JOIN exam_attempts ea ON ea.user_id = cm.user_id
        WHERE cm.institution_id = :iid
        GROUP BY cm.user_email, cm.cohort_label, cm.role
        ORDER BY cm.cohort_label, total_score DESC
    """), {"iid": institution_id}).mappings().all()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Institution", "Department", "Resident Email", "Cohort", "Role", "Exams Taken", "Total Score"])
    for r in rows:
        w.writerow([inst.name, inst.department, r["user_email"], r["cohort_label"], r["role"], r["exams_taken"], r["total_score"]])
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv", headers={"Content-Disposition": f"attachment; filename=inst_{inst.code}.csv"})
