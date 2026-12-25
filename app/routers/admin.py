"""Super Admin RBAC user management and audit log routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.entities import AuditLog, User, UserRole
from app.schemas.dto import UserCreateByAdmin, UserOut, UserUpdateByAdmin
from app.utils.audit import log_audit
from app.utils.deps import require_super_admin
from app.utils.security import hash_password

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/users")
def list_users(
    db: Session = Depends(get_db),
    _admin: User = Depends(require_super_admin),
) -> list[dict]:
    users = db.scalars(select(User).order_by(desc(User.created_at))).all()
    return [UserOut.model_validate(u).model_dump(mode="json") for u in users]


@router.post("/users", status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreateByAdmin,
    db: Session = Depends(get_db),
    admin: User = Depends(require_super_admin),
) -> dict:
    email = payload.email.lower().strip()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=400, detail="A user with this email already exists.")

    user = User(
        full_name=payload.full_name.strip(),
        email=email,
        password_hash=hash_password(payload.password),
        role=payload.role,
        is_active=True,
        institution=(payload.institution or "").strip() or None,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    log_audit(
        db,
        action="user_created_by_admin",
        actor=admin,
        target_type="user",
        target_id=user.id,
        details={"email": user.email, "role": user.role.value},
    )
    return UserOut.model_validate(user).model_dump(mode="json")


@router.patch("/users/{user_id}")
def update_user(
    user_id: str,
    payload: UserUpdateByAdmin,
    db: Session = Depends(get_db),
    admin: User = Depends(require_super_admin),
) -> dict:
    user = db.scalar(select(User).where(User.id == user_id))
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")

    # Guard against locking out the last active Super Admin
    if user.role == UserRole.SUPER_ADMIN:
        will_demote = payload.role is not None and payload.role != UserRole.SUPER_ADMIN
        will_deactivate = payload.is_active is False
        if will_demote or will_deactivate:
            active_admins = db.scalar(
                select(func.count(User.id)).where(
                    User.role == UserRole.SUPER_ADMIN, User.is_active.is_(True)
                )
            ) or 0
            if active_admins <= 1:
                raise HTTPException(
                    status_code=400,
                    detail="Cannot demote or deactivate the last active Super Admin.",
                )

    changes = {}
    if payload.role is not None:
        user.role = payload.role
        changes["role"] = payload.role.value
    if payload.is_active is not None:
        user.is_active = payload.is_active
        changes["is_active"] = payload.is_active
    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
        changes["full_name"] = user.full_name
    if payload.institution is not None:
        user.institution = payload.institution.strip() or None
        changes["institution"] = user.institution

    db.commit()
    db.refresh(user)
    log_audit(
        db,
        action="user_updated",
        actor=admin,
        target_type="user",
        target_id=user.id,
        details=changes,
    )
    return UserOut.model_validate(user).model_dump(mode="json")


@router.delete("/users/{user_id}")
def delete_user(
    user_id: str,
    db: Session = Depends(get_db),
    admin: User = Depends(require_super_admin),
) -> dict:
    if user_id == admin.id:
        raise HTTPException(status_code=400, detail="You cannot delete your own account.")
    user = db.scalar(select(User).where(User.id == user_id))
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")

    if user.role == UserRole.SUPER_ADMIN:
        admin_count = db.scalar(
            select(func.count(User.id)).where(User.role == UserRole.SUPER_ADMIN)
        ) or 0
        if admin_count <= 1:
            raise HTTPException(status_code=400, detail="Cannot delete the last Super Admin.")

    deleted_email = user.email
    db.delete(user)
    db.commit()
    log_audit(
        db,
        action="user_deleted",
        actor=admin,
        target_type="user",
        target_id=user_id,
        details={"email": deleted_email},
    )
    return {"deleted": True, "id": user_id}


@router.get("/audit-logs")
def list_audit_logs(
    limit: int = Query(default=60, ge=1, le=200),
    db: Session = Depends(get_db),
    _admin: User = Depends(require_super_admin),
) -> list[dict]:
    logs = db.scalars(select(AuditLog).order_by(desc(AuditLog.created_at)).limit(limit)).all()
    return [
        {
            "id": l.id,
            "actor_email": l.actor_email,
            "action": l.action,
            "target_type": l.target_type,
            "target_id": l.target_id,
            "details": l.details or {},
            "created_at": l.created_at.isoformat() if l.created_at else None,
        }
        for l in logs
    ]
