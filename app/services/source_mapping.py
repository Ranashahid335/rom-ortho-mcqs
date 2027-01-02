"""Source-section validation and deterministic category alignment for MCQs."""

from __future__ import annotations

import re
from collections.abc import Iterable

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import Category, McqSource, McqSourceSection


_SECTION_CATEGORY_CODES = {
    "trauma": ("TRM",),
    "spine": ("SPN",),
    "shoulder and elbow": ("SHL",),
    "knee and sports": ("KNE",),
    "pediatrics": ("PED",),
    "paediatrics": ("PED",),
    "recon": ("JNT", "ARP"),
    "hand": ("HND",),
    "hand and wrist": ("HND",),
    "foot and ankle": ("FNA",),
    "pathology": ("ONC",),
    "oncology": ("ONC",),
    "basic science": ("BSC",),
    "anatomy": ("BSC",),
    "total joint preservation and arthroplasty": ("JNT", "ARP"),
    "sports medicine": ("SPT",),
}


def _normalized_section_name(name: str) -> str:
    lowered = name.casefold().replace("&", " and ")
    return re.sub(r"[^a-z0-9]+", " ", lowered).strip()


def resolve_mcq_source(
    db: Session,
    source_id: str | None,
    source_section_id: str | None,
    explicit_category_id: int | None,
) -> tuple[int | None, McqSource | None, McqSourceSection | None]:
    source = db.get(McqSource, source_id) if source_id else None
    section = db.get(McqSourceSection, source_section_id) if source_section_id else None
    if source_id and (source is None or not source.is_active):
        raise HTTPException(status_code=422, detail="Selected source is missing or inactive.")
    if source_section_id and (section is None or not section.is_active):
        raise HTTPException(status_code=422, detail="Selected source sub-section is missing or inactive.")
    if section and not source:
        raise HTTPException(status_code=422, detail="A source must be selected with its sub-section.")
    if section and section.source_id != source.id:
        raise HTTPException(status_code=422, detail="Selected sub-section does not belong to the selected source.")

    if explicit_category_id is not None:
        if not db.get(Category, explicit_category_id):
            raise HTTPException(
                status_code=422,
                detail=f"Selected category_id {explicit_category_id} does not exist.",
            )
        return explicit_category_id, source, section
    if section is None:
        raise HTTPException(
            status_code=422,
            detail="Select an orthopaedic category or a source sub-section with a category mapping.",
        )

    codes = _SECTION_CATEGORY_CODES.get(_normalized_section_name(section.name))
    if not codes:
        raise HTTPException(
            status_code=422,
            detail=f"Source sub-section '{section.name}' has no category mapping; choose an orthopaedic category.",
        )
    category = None
    for code in codes:
        category = db.scalar(select(Category).where(Category.short_code == code))
        if category:
            break
    if not category:
        raise HTTPException(
            status_code=422,
            detail=f"No orthopaedic category is configured for source sub-section '{section.name}' ({'/'.join(codes)}).",
        )
    return category.id, source, section


def source_tags(tags: Iterable[str] | None, source: McqSource | None, section: McqSourceSection | None) -> list[str]:
    result = list(tags or [])
    for label in (source.name if source else None, section.name if section else None):
        if label and label not in result:
            result.append(label)
    return result
