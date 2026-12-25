"""15 Orthopaedic categories endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.entities import Category, MCQ, McqStatus, PracticeRecord, User, UserRole
from app.schemas.dto import CategoryUpdate
from app.utils.audit import log_audit
from app.utils.deps import get_optional_user, require_super_admin

router = APIRouter(prefix="/api/categories", tags=["categories"])


@router.get("")
def list_categories(
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_optional_user),
) -> list[dict]:
    categories = db.scalars(select(Category).order_by(Category.display_order, Category.id)).all()

    is_privileged = bool(
        current_user and current_user.role in (UserRole.SUPER_ADMIN, UserRole.AUTHORIZED_EDITOR)
    )
    mcq_q = select(MCQ.category_id, func.count(MCQ.id))
    if not is_privileged:
        mcq_q = mcq_q.where(MCQ.status == McqStatus.PUBLISHED)
    mcq_q = mcq_q.group_by(MCQ.category_id)
    mcq_counts = dict(db.execute(mcq_q).all())

    user_stats = {}
    if current_user:
        rows = db.execute(
            select(
                PracticeRecord.category_id,
                func.count(PracticeRecord.id),
                func.sum(case((PracticeRecord.is_correct.is_(True), 1), else_=0)),
            )
            .where(PracticeRecord.user_id == current_user.id)
            .group_by(PracticeRecord.category_id)
        ).all()
        for cat_id, attempted, correct in rows:
            attempted_i = int(attempted or 0)
            correct_i = int(correct or 0)
            user_stats[cat_id] = (
                attempted_i,
                round((correct_i / attempted_i) * 100) if attempted_i > 0 else 0,
            )

    return [
        {
            "id": c.id,
            "name": c.name,
            "slug": c.slug,
            "short_code": c.short_code,
            "description": c.description,
            "display_order": c.display_order,
            "mcq_count": int(mcq_counts.get(c.id, 0)),
            "attempted_count": user_stats.get(c.id, (0, 0))[0],
            "accuracy_percent": user_stats.get(c.id, (0, 0))[1],
        }
        for c in categories
    ]


@router.patch("/{category_id}")
def update_category(
    category_id: int,
    payload: CategoryUpdate,
    db: Session = Depends(get_db),
    admin: User = Depends(require_super_admin),
) -> dict:
    category = db.scalar(select(Category).where(Category.id == category_id))
    if not category:
        raise HTTPException(status_code=404, detail="Category not found.")

    if payload.name is not None:
        category.name = payload.name.strip()
    if payload.description is not None:
        category.description = payload.description.strip()

    db.commit()
    db.refresh(category)
    log_audit(
        db,
        action="category_updated",
        actor=admin,
        target_type="category",
        target_id=str(category.id),
        details={"name": category.name},
    )
    return {
        "id": category.id,
        "name": category.name,
        "slug": category.slug,
        "short_code": category.short_code,
        "description": category.description,
        "display_order": category.display_order,
    }
