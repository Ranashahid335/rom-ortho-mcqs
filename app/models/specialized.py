import uuid
from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DateTime, Integer, JSON, String, Text
from app.database import Base

def _uuid() -> str:
    return str(uuid.uuid4())

def _now():
    return datetime.now(timezone.utc)

class SpecializedModule(Base):
    __tablename__ = "specialized_modules"
    id = Column(String(36), primary_key=True, default=_uuid)
    mode = Column(String(32), nullable=False)
    title = Column(String(200), nullable=False)
    category = Column(String(100), default="General Orthopaedics")
    difficulty = Column(String(20), default="Medium")
    image_url = Column(Text, default="")
    structured_payload = Column(JSON, nullable=False, default=dict)
    reference_book = Column(String(200), default="")
    is_published = Column(Boolean, default=True)
    created_by = Column(String(36), default="")
    created_at = Column(DateTime(timezone=True), default=_now)

class SpecializedAttempt(Base):
    __tablename__ = "specialized_attempts"
    id = Column(String(36), primary_key=True, default=_uuid)
    user_id = Column(String(36), nullable=False)
    module_id = Column(String(36), nullable=True)
    mode = Column(String(32), nullable=False)
    score = Column(Integer, default=0)
    total_steps = Column(Integer, default=1)
    responses = Column(JSON, default=dict)
    completed_at = Column(DateTime(timezone=True), default=_now)
