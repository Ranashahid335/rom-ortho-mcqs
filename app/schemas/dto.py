"""Pydantic v2 request and response schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Dict, List, Optional

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.models.entities import DifficultyLevel, McqStatus, UserRole


# ---- Auth & Users ----

class RegisterRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)
    institution: Optional[str] = Field(default=None, max_length=160)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=1, max_length=128)


class AdminSetupRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)
    institution: Optional[str] = Field(default="ROM – RANA'S Ortho MCQs", max_length=160)


class UserCreateByAdmin(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)
    role: UserRole = UserRole.READER
    institution: Optional[str] = Field(default=None, max_length=160)


class UserUpdateByAdmin(BaseModel):
    role: Optional[UserRole] = None
    is_active: Optional[bool] = None
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    institution: Optional[str] = Field(default=None, max_length=160)


class UserOut(BaseModel):
    id: str
    full_name: str
    email: str
    role: UserRole
    is_active: bool
    institution: Optional[str] = None
    created_at: datetime
    last_login_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


# ---- Categories ----

class CategoryUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    description: Optional[str] = None


class CategoryCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    short_code: str = Field(..., min_length=2, max_length=12)
    description: str = Field(default="", max_length=4000)


class TopicCreate(BaseModel):
    category_id: int
    name: str = Field(..., min_length=2, max_length=160)
    description: str = Field(default="", max_length=4000)
    parent_id: Optional[int] = None


class MCQReportCreate(BaseModel):
    reason: str = Field(..., pattern="^(incorrect_answer|unclear|duplicate|outdated|other)$")
    details: Optional[str] = Field(default=None, max_length=2000)


class MCQReportResolution(BaseModel):
    status: str = Field(..., pattern="^(resolved|dismissed)$")
    resolution: str = Field(..., min_length=2, max_length=2000)


class MCQReviewRequest(BaseModel):
    approved: bool
    notes: Optional[str] = Field(default=None, max_length=2000)


class CategoryOut(BaseModel):
    id: int
    name: str
    slug: str
    short_code: str
    description: str
    display_order: int
    mcq_count: int = 0
    attempted_count: int = 0
    accuracy_percent: int = 0


# ---- MCQs ----

class McqBase(BaseModel):
    category_id: Optional[int] = None
    source_id: Optional[str] = None
    source_section_id: Optional[str] = None
    reference_detail: Optional[str] = Field(default=None, max_length=255)
    question_text: str = Field(..., min_length=8)
    options: Dict[str, str]
    correct_option: str = Field(..., min_length=1, max_length=2)
    explanation: str = Field(default="")
    reference: Optional[str] = Field(default=None, max_length=255)
    question_image_url: Optional[str] = None
    explanation_image_url: Optional[str] = None
    option_a_explanation: Optional[str] = None
    option_b_explanation: Optional[str] = None
    option_c_explanation: Optional[str] = None
    option_d_explanation: Optional[str] = None
    option_e_explanation: Optional[str] = None
    subtopic: Optional[str] = Field(default=None, max_length=160)
    topic_id: Optional[int] = None
    reference_book: Optional[str] = Field(default=None, max_length=255)
    book_edition: Optional[str] = Field(default=None, max_length=80)
    chapter_page: Optional[str] = Field(default=None, max_length=120)
    exam_source: Optional[str] = Field(default=None, max_length=160)
    exam_year: Optional[int] = Field(default=None, ge=1900, le=2200)
    author: Optional[str] = Field(default=None, max_length=160)
    reviewer: Optional[str] = Field(default=None, max_length=160)
    publication_status: Optional[str] = Field(
        default=None, pattern="^(draft|pending|published)$"
    )

    difficulty: DifficultyLevel = DifficultyLevel.MEDIUM
    status: McqStatus = McqStatus.PUBLISHED
    tags: List[str] = Field(default_factory=list)

    @field_validator("options")
    @classmethod
    def validate_options(cls, v: Dict[str, str]) -> Dict[str, str]:
        cleaned = {k.strip().upper(): (val or "").strip() for k, val in v.items() if (val or "").strip()}
        if len(cleaned) < 2:
            raise ValueError("At least 2 non-empty answer options are required.")
        return cleaned

    @field_validator("correct_option")
    @classmethod
    def validate_correct(cls, v: str) -> str:
        c = v.strip().upper()
        if c not in {"A", "B", "C", "D", "E", "F"}:
            raise ValueError("correct_option must be one of A, B, C, D, E, F.")
        return c


class McqCreate(McqBase):
    allow_duplicate: bool = False


class McqUpdate(BaseModel):
    category_id: Optional[int] = None
    source_id: Optional[str] = None
    source_section_id: Optional[str] = None
    reference_detail: Optional[str] = Field(default=None, max_length=255)
    question_text: Optional[str] = Field(default=None, min_length=8)
    options: Optional[Dict[str, str]] = None
    correct_option: Optional[str] = None
    explanation: Optional[str] = None
    reference: Optional[str] = None
    question_image_url: Optional[str] = None
    explanation_image_url: Optional[str] = None
    option_a_explanation: Optional[str] = None
    option_b_explanation: Optional[str] = None
    option_c_explanation: Optional[str] = None
    option_d_explanation: Optional[str] = None
    option_e_explanation: Optional[str] = None
    subtopic: Optional[str] = Field(default=None, max_length=160)
    topic_id: Optional[int] = None
    reference_book: Optional[str] = Field(default=None, max_length=255)
    book_edition: Optional[str] = Field(default=None, max_length=80)
    chapter_page: Optional[str] = Field(default=None, max_length=120)
    exam_source: Optional[str] = Field(default=None, max_length=160)
    exam_year: Optional[int] = Field(default=None, ge=1900, le=2200)
    author: Optional[str] = Field(default=None, max_length=160)
    reviewer: Optional[str] = Field(default=None, max_length=160)
    publication_status: Optional[str] = Field(
        default=None, pattern="^(draft|pending|published)$"
    )

    difficulty: Optional[DifficultyLevel] = None
    status: Optional[McqStatus] = None
    tags: Optional[List[str]] = None

    @field_validator("correct_option")
    @classmethod
    def validate_correct(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        c = v.strip().upper()
        if c not in {"A", "B", "C", "D", "E", "F"}:
            raise ValueError("correct_option must be one of A, B, C, D, E, F.")
        return c


class PracticeAnswerRequest(BaseModel):
    mcq_id: str
    selected_option: str


# ---- Exams ----

class ExamStartRequest(BaseModel):
    mode: str = Field(default="mock", pattern="^(mock|practice)$")
    exam_type: Optional[str] = Field(default=None, pattern="^(practice|timed|full_mock|subject|topic|incorrect|bookmarked|random|image_based|clinical_case)$")
    title: Optional[str] = Field(default=None, min_length=1, max_length=160)
    category_ids: List[int] = Field(default_factory=list)
    topics: List[str] = Field(default_factory=list, max_length=30)
    question_count: int = Field(default=20, ge=1, le=200)
    duration_minutes: Optional[int] = Field(default=30, ge=1, le=300)
    difficulty: Optional[DifficultyLevel] = None
    negative_marking_enabled: bool = False
    negative_marking_value: float = Field(default=0.25, ge=0, le=1)
    include_attempted: bool = True


class ExamSaveAnswerRequest(BaseModel):
    mcq_id: str
    selected_option: Optional[str] = Field(default=None, max_length=4)
    is_flagged: Optional[bool] = None


class ExamSubmitRequest(BaseModel):
    time_spent_seconds: int = Field(default=0, ge=0, le=36000)


# ---- PDF Bulk Import ----

class PdfImportItem(BaseModel):
    category_id: Optional[int] = None
    source_id: Optional[str] = None
    source_section_id: Optional[str] = None
    reference_detail: Optional[str] = Field(default=None, max_length=255)
    topic_id: Optional[int] = None
    question_text: str = Field(..., min_length=8)
    options: Dict[str, str]
    correct_option: str = "A"
    explanation: str = ""
    reference: Optional[str] = None
    question_image_url: Optional[str] = None
    explanation_image_url: Optional[str] = None
    option_a_explanation: Optional[str] = None
    option_b_explanation: Optional[str] = None
    option_c_explanation: Optional[str] = None
    option_d_explanation: Optional[str] = None
    option_e_explanation: Optional[str] = None
    subtopic: Optional[str] = Field(default=None, max_length=160)
    reference_book: Optional[str] = Field(default=None, max_length=255)
    book_edition: Optional[str] = Field(default=None, max_length=80)
    chapter_page: Optional[str] = Field(default=None, max_length=120)
    exam_source: Optional[str] = Field(default=None, max_length=160)
    exam_year: Optional[int] = Field(default=None, ge=1900, le=2200)
    author: Optional[str] = Field(default=None, max_length=160)
    reviewer: Optional[str] = Field(default=None, max_length=160)

    difficulty: DifficultyLevel = DifficultyLevel.MEDIUM
    status: McqStatus = McqStatus.PUBLISHED
    selected: bool = True
    allow_duplicate: bool = False


class PdfBulkImportRequest(BaseModel):
    upload_id: str
    items: List[PdfImportItem]
