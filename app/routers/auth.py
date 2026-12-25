"""Authentication & first-run Super Admin setup routes."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models.entities import User, UserRole
from app.schemas.dto import AdminSetupRequest, LoginRequest, RegisterRequest, UserOut
from app.utils.audit import log_audit
from app.utils.deps import get_current_user, get_optional_user
from app.utils.security import create_access_token, hash_password, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _set_auth_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        key=settings.cookie_name,
        value=token,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        max_age=settings.access_token_expire_minutes * 60,
        path="/",
    )


@router.get("/setup-status")
def setup_status(db: Session = Depends(get_db)) -> dict:
    """Indicate whether a Super Admin account already exists."""
    admin_count = db.scalar(
        select(func.count(User.id)).where(User.role == UserRole.SUPER_ADMIN)
    ) or 0
    user_count = db.scalar(select(func.count(User.id))) or 0
    return {
        "needs_super_admin_setup": admin_count == 0,
        "total_users": user_count,
    }


@router.post("/setup-admin", status_code=status.HTTP_201_CREATED)
def setup_initial_super_admin(
    payload: AdminSetupRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> dict:
    """One-time Super Admin bootstrap. Permanently locked once any Super Admin exists."""
    admin_count = db.scalar(
        select(func.count(User.id)).where(User.role == UserRole.SUPER_ADMIN)
    ) or 0
    if admin_count > 0:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="A Super Admin already exists. Please sign in normally.",
        )
    email = payload.email.lower().strip()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=400, detail="Email is already registered.")

    admin = User(
        full_name=payload.full_name.strip(),
        email=email,
        password_hash=hash_password(payload.password),
        role=UserRole.SUPER_ADMIN,
        is_active=True,
        institution=(payload.institution or "").strip() or None,
        last_login_at=datetime.now(timezone.utc),
    )
    db.add(admin)
    db.commit()
    db.refresh(admin)

    token = create_access_token(subject=admin.id, role=admin.role.value, email=admin.email)
    _set_auth_cookie(response, token)
    log_audit(db, action="super_admin_initialized", actor=admin, target_type="user", target_id=admin.id)

    return {
        "access_token": token,
        "token_type": "bearer",
        "user": UserOut.model_validate(admin).model_dump(mode="json"),
    }


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> dict:
    """Self-registration always assigns the Reader role to prevent privilege escalation."""
    email = payload.email.lower().strip()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=400, detail="An account with this email already exists.")

    user = User(
        full_name=payload.full_name.strip(),
        email=email,
        password_hash=hash_password(payload.password),
        role=UserRole.READER,
        is_active=True,
        institution=(payload.institution or "").strip() or None,
        last_login_at=datetime.now(timezone.utc),
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    token = create_access_token(subject=user.id, role=user.role.value, email=user.email)
    _set_auth_cookie(response, token)
    log_audit(db, action="user_registered", actor=user, target_type="user", target_id=user.id)

    return {
        "access_token": token,
        "token_type": "bearer",
        "user": UserOut.model_validate(user).model_dump(mode="json"),
    }


@router.post("/login")
def login(
    payload: LoginRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> dict:
    email = payload.email.lower().strip()
    user = db.scalar(select(User).where(User.email == email))
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account has been deactivated. Contact the Super Admin.",
        )

    user.last_login_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(user)

    token = create_access_token(subject=user.id, role=user.role.value, email=user.email)
    _set_auth_cookie(response, token)

    return {
        "access_token": token,
        "token_type": "bearer",
        "user": UserOut.model_validate(user).model_dump(mode="json"),
    }


@router.post("/logout")
def logout(response: Response) -> dict:
    settings = get_settings()
    response.delete_cookie(key=settings.cookie_name, path="/")
    return {"message": "Signed out successfully."}


@router.get("/me")
def me(current_user: User = Depends(get_current_user)) -> dict:
    return UserOut.model_validate(current_user).model_dump(mode="json")


@router.get("/session")
def session_info(user: User | None = Depends(get_optional_user)) -> dict:
    if not user:
        return {"authenticated": False, "user": None}
    return {"authenticated": True, "user": UserOut.model_validate(user).model_dump(mode="json")}
