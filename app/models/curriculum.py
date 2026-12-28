import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, DateTime, String, Text
from app.database import Base

def _uuid() -> str:
    return str(uuid.uuid4())

def _now():
    return datetime.now(timezone.utc)

class CurriculumDocument(Base):
    __tablename__ = "curriculum_documents"
    id = Column(String(36), primary_key=True, default=_uuid)
    program = Column(String(40), nullable=False)
    title = Column(String(200), nullable=False)
    version_label = Column(String(80), default="")
    verification_status = Column(String(40), default="PENDING_OFFICIAL_UPLOAD")
    source_note = Column(Text, default="")
    uploaded_by = Column(String(36), default="")
    created_at = Column(DateTime(timezone=True), default=_now)

class McqCurriculumTag(Base):
    __tablename__ = "mcq_curriculum_tags"
    id = Column(String(36), primary_key=True, default=_uuid)
    mcq_id = Column(String(36), nullable=False)
    program = Column(String(40), nullable=False)
    module_code = Column(String(80), default="")
    topic_label = Column(String(160), default="")
    tagged_by = Column(String(36), default="")
    created_at = Column(DateTime(timezone=True), default=_now)

class ClinicalCompetencyLog(Base):
    __tablename__ = "clinical_competency_logs"
    id = Column(String(36), primary_key=True, default=_uuid)
    user_id = Column(String(36), nullable=False)
    program = Column(String(40), default="FCPS-II")
    assessment_type = Column(String(40), nullable=False)
    case_title = Column(String(200), nullable=False)
    anatomical_region = Column(String(80), default="General Orthopaedics")
    supervision_level = Column(String(60), default="Performed under supervision")
    supervisor_name = Column(String(120), default="")
    reflection_notes = Column(Text, default="")
    logged_date = Column(String(20), nullable=False)
    created_at = Column(DateTime(timezone=True), default=_now)
