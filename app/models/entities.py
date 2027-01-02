"""SQLAlchemy PostgreSQL ORM models for ROM – RANA'S Ortho MCQs."""

from __future__ import annotations

import enum
import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())


class UserRole(str, enum.Enum):
    SUPER_ADMIN = "super_admin"
    AUTHORIZED_EDITOR = "authorized_editor"
    READER = "reader"


class DifficultyLevel(str, enum.Enum):
    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"


class McqStatus(str, enum.Enum):
    PUBLISHED = "published"
    DRAFT = "draft"


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(
        Enum(UserRole, name="user_role", native_enum=False, length=32),
        default=UserRole.READER,
        nullable=False,
        index=True,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    institution: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    last_login_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    mcqs_created: Mapped[list["MCQ"]] = relationship(back_populates="creator", foreign_keys="MCQ.created_by")
    exam_attempts: Mapped[list["ExamAttempt"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    bookmarks: Mapped[list["Bookmark"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    pdf_uploads: Mapped[list["PdfUpload"]] = relationship(back_populates="uploader")


class Category(Base):
    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    slug: Mapped[str] = mapped_column(String(120), unique=True, index=True, nullable=False)
    short_code: Mapped[str] = mapped_column(String(12), unique=True, nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    display_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    mcqs: Mapped[list["MCQ"]] = relationship(back_populates="category")
    topics: Mapped[list["Topic"]] = relationship(back_populates="category")


class Topic(Base):
    __tablename__ = "topics"
    __table_args__ = (
        UniqueConstraint("category_id", "parent_id", "name", name="uq_topic_parent_name"),
        Index("ix_topics_category_parent", "category_id", "parent_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    category_id: Mapped[int] = mapped_column(
        ForeignKey("categories.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    parent_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("topics.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_by: Mapped[Optional[str]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    category: Mapped["Category"] = relationship(back_populates="topics")
    parent: Mapped[Optional["Topic"]] = relationship(
        remote_side="Topic.id", back_populates="children"
    )
    children: Mapped[list["Topic"]] = relationship(back_populates="parent")


class McqSource(Base):
    __tablename__ = "mcq_sources"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)
    code: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    sections: Mapped[list["McqSourceSection"]] = relationship(
        back_populates="source", cascade="all, delete-orphan", order_by="McqSourceSection.sort_order"
    )
    mcqs: Mapped[list["MCQ"]] = relationship(back_populates="source")


class McqSourceSection(Base):
    __tablename__ = "mcq_source_sections"
    __table_args__ = (
        UniqueConstraint("source_id", "name", name="uq_mcq_source_section_name"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    source_id: Mapped[str] = mapped_column(
        ForeignKey("mcq_sources.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    source: Mapped["McqSource"] = relationship(back_populates="sections")
    mcqs: Mapped[list["MCQ"]] = relationship(back_populates="source_section")


class MCQ(Base):
    __tablename__ = "mcqs"
    __table_args__ = (
        Index("ix_mcqs_cat_status_diff", "category_id", "status", "difficulty"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id", ondelete="RESTRICT"), nullable=False, index=True)
    source_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("mcq_sources.id", ondelete="SET NULL", name="fk_mcqs_source_id"),
        nullable=True,
        index=True,
    )
    source_section_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("mcq_source_sections.id", ondelete="SET NULL", name="fk_mcqs_source_section_id"),
        nullable=True,
        index=True,
    )
    reference_detail: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    options: Mapped[dict] = mapped_column(JSON, nullable=False)  # {"A": "...", "B": "...", "C": "...", "D": "...", ...}
    correct_option: Mapped[str] = mapped_column(String(4), nullable=False)  # "A", "B", "C", "D", or "E"
    explanation: Mapped[str] = mapped_column(Text, default="", nullable=False)
    reference: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    question_image_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    explanation_image_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    option_a_explanation: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    option_b_explanation: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    option_c_explanation: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    option_d_explanation: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    option_e_explanation: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    subtopic: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    topic_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("topics.id", ondelete="SET NULL"), nullable=True, index=True
    )
    reference_book: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    book_edition: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    chapter_page: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    exam_source: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    exam_year: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    author: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    reviewer: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    publication_status: Mapped[Optional[str]] = mapped_column(String(16), nullable=True, index=True)
    submitted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    published_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    difficulty: Mapped[DifficultyLevel] = mapped_column(
        Enum(DifficultyLevel, name="difficulty_level", native_enum=False, length=16),
        default=DifficultyLevel.MEDIUM,
        nullable=False,
        index=True,
    )
    status: Mapped[McqStatus] = mapped_column(
        Enum(McqStatus, name="mcq_status", native_enum=False, length=16),
        default=McqStatus.PUBLISHED,
        nullable=False,
        index=True,
    )
    tags: Mapped[Optional[list]] = mapped_column(JSON, default=list, nullable=True)
    source_pdf_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("pdf_uploads.id", ondelete="SET NULL"), nullable=True
    )
    created_by: Mapped[Optional[str]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    updated_by: Mapped[Optional[str]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    category: Mapped["Category"] = relationship(back_populates="mcqs")
    source: Mapped[Optional["McqSource"]] = relationship(back_populates="mcqs")
    source_section: Mapped[Optional["McqSourceSection"]] = relationship(back_populates="mcqs")
    creator: Mapped[Optional["User"]] = relationship(back_populates="mcqs_created", foreign_keys=[created_by])
    source_pdf: Mapped[Optional["PdfUpload"]] = relationship(back_populates="imported_mcqs")
    topic: Mapped[Optional["Topic"]] = relationship()


class MCQVersion(Base):
    __tablename__ = "mcq_versions"
    __table_args__ = (
        UniqueConstraint("mcq_id", "version_number", name="uq_mcq_version_number"),
        Index("ix_mcq_versions_mcq_created", "mcq_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    mcq_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("mcqs.id", ondelete="CASCADE"), nullable=False
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)
    changed_by: Mapped[Optional[str]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class MCQReport(Base):
    __tablename__ = "mcq_reports"
    __table_args__ = (Index("ix_mcq_reports_status_created", "status", "created_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    mcq_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("mcqs.id", ondelete="CASCADE"), nullable=False
    )
    reported_by: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    reason: Mapped[str] = mapped_column(String(48), nullable=False)
    details: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="open", nullable=False)
    resolved_by: Mapped[Optional[str]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    resolution: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class PdfUpload(Base):
    __tablename__ = "pdf_uploads"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    uploaded_by: Mapped[Optional[str]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    extraction_method: Mapped[str] = mapped_column(String(64), default="pypdf", nullable=False)
    force_ocr: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    total_pages: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    pypdf_pages: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    ocr_pages: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    detected_mcq_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    imported_mcq_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="completed", nullable=False)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    extracted_text_preview: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    uploader: Mapped[Optional["User"]] = relationship(back_populates="pdf_uploads")
    imported_mcqs: Mapped[list["MCQ"]] = relationship(back_populates="source_pdf")


class ExamAttempt(Base):
    __tablename__ = "exam_attempts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    mode: Mapped[str] = mapped_column(String(20), nullable=False, default="mock")  # "practice" | "mock"
    exam_type: Mapped[str] = mapped_column(String(32), nullable=False, default="full_mock")
    title: Mapped[str] = mapped_column(String(160), nullable=False, default="Ortho Assessment")
    category_ids: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    question_ids: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    filter_settings: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    negative_marking_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    negative_marking_value: Mapped[float] = mapped_column(Float, default=0.25, nullable=False)
    include_attempted: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    total_questions: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    answered_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    correct_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    incorrect_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    unattempted_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_score: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    score_percent: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duration_minutes: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    time_spent_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="in_progress")  # in_progress | completed
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    submitted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    user: Mapped["User"] = relationship(back_populates="exam_attempts")
    answers: Mapped[list["ExamAnswer"]] = relationship(back_populates="attempt", cascade="all, delete-orphan")


class ExamAnswer(Base):
    __tablename__ = "exam_answers"
    __table_args__ = (
        UniqueConstraint("attempt_id", "mcq_id", name="uq_attempt_mcq"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    attempt_id: Mapped[str] = mapped_column(ForeignKey("exam_attempts.id", ondelete="CASCADE"), nullable=False, index=True)
    mcq_id: Mapped[str] = mapped_column(ForeignKey("mcqs.id", ondelete="CASCADE"), nullable=False, index=True)
    selected_option: Mapped[Optional[str]] = mapped_column(String(4), nullable=True)
    option_order: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    question_snapshot: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    awarded_points: Mapped[float] = mapped_column(Float, default=0, nullable=False)
    is_correct: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_flagged: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    answered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    attempt: Mapped["ExamAttempt"] = relationship(back_populates="answers")


class PracticeRecord(Base):
    """Stores per-question practice history so Readers get spaced wrong-answer review & analytics."""
    __tablename__ = "practice_records"
    __table_args__ = (
        Index("ix_practice_user_mcq", "user_id", "mcq_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    mcq_id: Mapped[str] = mapped_column(ForeignKey("mcqs.id", ondelete="CASCADE"), nullable=False, index=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id", ondelete="CASCADE"), nullable=False, index=True)
    selected_option: Mapped[str] = mapped_column(String(4), nullable=False)
    is_correct: Mapped[bool] = mapped_column(Boolean, nullable=False)
    answered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class Bookmark(Base):
    __tablename__ = "bookmarks"
    __table_args__ = (
        UniqueConstraint("user_id", "mcq_id", name="uq_user_bookmark_mcq"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    mcq_id: Mapped[str] = mapped_column(ForeignKey("mcqs.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    user: Mapped["User"] = relationship(back_populates="bookmarks")


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    actor_id: Mapped[Optional[str]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    actor_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    action: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    target_type: Mapped[Optional[str]] = mapped_column(String(48), nullable=True)
    target_id: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    details: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
