"""R3 ORM models for Personal Learning Centre & Spaced Repetition."""
from __future__ import annotations
import uuid
from datetime import datetime, timezone
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.database import Base

def _utcnow() -> datetime: return datetime.now(timezone.utc)
def _uuid() -> str: return str(uuid.uuid4())

class UserLearningPreference(Base):
    __tablename__ = "user_learning_preferences"
    user_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    incorrect_interval_days: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    uncertain_interval_days: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    confident_interval_days: Mapped[int] = mapped_column(Integer, nullable=False, default=7)
    daily_goal_mcqs: Mapped[int] = mapped_column(Integer, nullable=False, default=20)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)

class UserMcqNote(Base):
    __tablename__ = "user_mcq_notes"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    mcq_id: Mapped[str] = mapped_column(String(36), ForeignKey("mcqs.id", ondelete="CASCADE"), nullable=False, index=True)
    note_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)

class UserMcqSpacedRepetition(Base):
    __tablename__ = "user_mcq_spaced_repetition"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    mcq_id: Mapped[str] = mapped_column(String(36), ForeignKey("mcqs.id", ondelete="CASCADE"), nullable=False, index=True)
    mastery_level: Mapped[str] = mapped_column(String(24), nullable=False, default="new")
    confidence: Mapped[str] = mapped_column(String(24), nullable=False, default="uncertain")
    is_difficult: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    repetitions: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    incorrect_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    correct_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    interval_days: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    ease_factor: Mapped[float] = mapped_column(Float, nullable=False, default=2.5)
    last_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_review_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)

class UserCollection(Base):
    __tablename__ = "user_collections"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    color: Mapped[str] = mapped_column(String(32), nullable=False, default="#2563eb")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)

class UserCollectionItem(Base):
    __tablename__ = "user_collection_items"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    collection_id: Mapped[str] = mapped_column(String(36), ForeignKey("user_collections.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    mcq_id: Mapped[str] = mapped_column(String(36), ForeignKey("mcqs.id", ondelete="CASCADE"), nullable=False, index=True)
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)

class UserSavedExam(Base):
    __tablename__ = "user_saved_exams"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    exam_type: Mapped[str] = mapped_column(String(32), nullable=False, default="practice")
    category_ids: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    topic_ids: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    difficulty: Mapped[str | None] = mapped_column(String(32), nullable=True)
    question_count: Mapped[int] = mapped_column(Integer, nullable=False, default=20)
    duration_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    negative_marking_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    negative_marking_value: Mapped[float] = mapped_column(Float, nullable=False, default=0.25)
    include_attempted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
