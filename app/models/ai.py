"""R6 AI assistant tables. Mirrors migrations/005_ai_assistant.sql."""

from __future__ import annotations

from sqlalchemy import JSON, Column, DateTime, String, Text

from app.database import Base
from app.models.entities import new_uuid, utcnow


class AIGeneration(Base):
    """One AI request, used for the per-user daily limit."""

    __tablename__ = "ai_generations"

    id = Column(String(36), primary_key=True, default=new_uuid)
    user_id = Column(String(36), nullable=False)
    mcq_id = Column(String(36), nullable=True)
    tool = Column(String(40), nullable=False)
    model = Column(String(120), nullable=False, default="")
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class AISuggestion(Base):
    """An AI editorial flag waiting for a human decision. Never applied automatically."""

    __tablename__ = "ai_suggestions"

    id = Column(String(36), primary_key=True, default=new_uuid)
    mcq_id = Column(String(36), nullable=False)
    mcq_updated_at = Column(String(40), nullable=False, default="")
    flags = Column(JSON, nullable=False, default=list)
    rationale = Column(Text, nullable=False, default="")
    proposed_changes = Column(JSON, nullable=False, default=dict)
    reference_suggestions = Column(JSON, nullable=False, default=list)
    model = Column(String(120), nullable=False, default="")
    status = Column(String(16), nullable=False, default="PENDING")
    created_by = Column(String(36), nullable=False)
    reviewed_by = Column(String(36), nullable=True)
    review_note = Column(Text, nullable=False, default="")
    applied_changes = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
