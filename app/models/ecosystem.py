import uuid
from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, JSON, String, Text
from app.database import Base

def _uuid() -> str:
    return str(uuid.uuid4())

def _now():
    return datetime.now(timezone.utc)

class ResidentProfile(Base):
    __tablename__ = "resident_profiles"
    user_id = Column(String(36), primary_key=True)
    display_name = Column(String(120), nullable=False, default="")
    institution = Column(String(160), default="")
    specialty = Column(String(100), default="Orthopaedics")
    training_level = Column(String(30), default="FCPS")
    training_year = Column(Integer, default=1)
    avatar_url = Column(Text, default="")
    leaderboard_opt_in = Column(Boolean, default=False)
    updated_at = Column(DateTime(timezone=True), default=_now, onupdate=_now)

class StudyGroup(Base):
    __tablename__ = "study_groups"
    id = Column(String(36), primary_key=True, default=_uuid)
    name = Column(String(150), nullable=False)
    description = Column(Text, default="")
    institution = Column(String(160), default="")
    invite_code = Column(String(24), unique=True, nullable=False)
    created_by = Column(String(36), nullable=False)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), default=_now)

class StudyGroupMember(Base):
    __tablename__ = "study_group_members"
    id = Column(String(36), primary_key=True, default=_uuid)
    group_id = Column(String(36), ForeignKey("study_groups.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(String(36), nullable=False)
    role = Column(String(20), nullable=False, default="MEMBER")
    status = Column(String(20), nullable=False, default="PENDING")
    joined_at = Column(DateTime(timezone=True), default=_now)

class StudyGroupCollection(Base):
    __tablename__ = "study_group_collections"
    id = Column(String(36), primary_key=True, default=_uuid)
    group_id = Column(String(36), ForeignKey("study_groups.id", ondelete="CASCADE"), nullable=False)
    collection_id = Column(String(36), nullable=False)
    shared_by = Column(String(36), nullable=False)
    shared_at = Column(DateTime(timezone=True), default=_now)

class FacultyExam(Base):
    __tablename__ = "faculty_exams"
    id = Column(String(36), primary_key=True, default=_uuid)
    title = Column(String(200), nullable=False)
    description = Column(Text, default="")
    created_by = Column(String(36), nullable=False)
    duration_minutes = Column(Integer, nullable=False, default=60)
    starts_at = Column(DateTime(timezone=True), nullable=False)
    ends_at = Column(DateTime(timezone=True), nullable=False)
    mcq_ids = Column(JSON, nullable=False, default=list)
    is_published = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), default=_now)

class FacultyExamAssignment(Base):
    __tablename__ = "faculty_exam_assignments"
    id = Column(String(36), primary_key=True, default=_uuid)
    exam_id = Column(String(36), ForeignKey("faculty_exams.id", ondelete="CASCADE"), nullable=False)
    target_type = Column(String(20), nullable=False)
    target_id = Column(String(36), nullable=False)
    assigned_at = Column(DateTime(timezone=True), default=_now)

class FacultyExamSubmission(Base):
    __tablename__ = "faculty_exam_submissions"
    id = Column(String(36), primary_key=True, default=_uuid)
    exam_id = Column(String(36), ForeignKey("faculty_exams.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(String(36), nullable=False)
    status = Column(String(20), nullable=False, default="IN_PROGRESS")
    answers = Column(JSON, default=dict)
    score = Column(Integer, default=0)
    total_questions = Column(Integer, default=0)
    started_at = Column(DateTime(timezone=True), default=_now)
    submitted_at = Column(DateTime(timezone=True), nullable=True)

class McqDiscussion(Base):
    __tablename__ = "mcq_discussions"
    id = Column(String(36), primary_key=True, default=_uuid)
    mcq_id = Column(String(36), nullable=False)
    parent_id = Column(String(36), ForeignKey("mcq_discussions.id", ondelete="CASCADE"), nullable=True)
    user_id = Column(String(36), nullable=False)
    author_name = Column(String(120), default="Resident")
    body = Column(Text, nullable=False)
    reference_citation = Column(Text, default="")
    is_hidden = Column(Boolean, default=False)
    is_pinned = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), default=_now)

class DiscussionReport(Base):
    __tablename__ = "discussion_reports"
    id = Column(String(36), primary_key=True, default=_uuid)
    discussion_id = Column(String(36), ForeignKey("mcq_discussions.id", ondelete="CASCADE"), nullable=False)
    reported_by = Column(String(36), nullable=False)
    reason = Column(String(255), nullable=False)
    status = Column(String(20), default="OPEN")
    created_at = Column(DateTime(timezone=True), default=_now)
