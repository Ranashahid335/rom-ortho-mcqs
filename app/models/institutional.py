import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, DateTime, ForeignKey, JSON, String
from app.database import Base

def _uuid() -> str:
    return str(uuid.uuid4())

def _now():
    return datetime.now(timezone.utc)

class Institution(Base):
    __tablename__ = "institutions"
    id = Column(String(36), primary_key=True, default=_uuid)
    name = Column(String(160), unique=True, nullable=False)
    department = Column(String(120), default="Orthopaedics")
    code = Column(String(32), unique=True, nullable=False)
    created_by = Column(String(36), nullable=False)
    created_at = Column(DateTime(timezone=True), default=_now)

class CohortMembership(Base):
    __tablename__ = "cohort_memberships"
    id = Column(String(36), primary_key=True, default=_uuid)
    institution_id = Column(String(36), ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(String(36), nullable=False)
    user_email = Column(String(160), default="")
    cohort_label = Column(String(80), default="PGY-1")
    role = Column(String(30), default="READER")
    created_at = Column(DateTime(timezone=True), default=_now)
