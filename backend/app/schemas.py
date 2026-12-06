from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class RegisterIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)

    @field_validator("password")
    @classmethod
    def strong_password(cls, v: str) -> str:
        if not (any(c.isdigit() for c in v) and any(c.isalpha() for c in v)):
            raise ValueError("Password must contain letters and numbers")
        return v

    @field_validator("name")
    @classmethod
    def clean_name(cls, v: str) -> str:
        return " ".join(v.split())


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    email: str
    role: str
    created_at: datetime


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class CaseIn(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    description: str = Field("", max_length=5000)
    priority: Literal["low", "medium", "high"] = "medium"


class CaseUpdate(BaseModel):
    title: str | None = Field(None, min_length=3, max_length=200)
    description: str | None = Field(None, max_length=5000)
    priority: Literal["low", "medium", "high"] | None = None
    status: Literal["open", "in_review", "closed"] | None = None


class CaseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str
    description: str
    status: str
    priority: str
    created_at: datetime
    document_count: int = 0
    flagged_count: int = 0


class DocumentBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    case_id: int
    filename: str
    mime_type: str
    size_bytes: int
    status: str
    doc_type: str | None
    doc_type_confidence: float | None
    compliance_status: str | None
    risk_score: float | None
    reviewed: bool
    created_at: datetime


class DocumentOut(DocumentBrief):
    error: str | None
    extraction_method: str | None
    page_count: int
    ocr_confidence: float | None
    text: str
    summary: str
    key_points: list
    fields: list
    entities: list
    pii: list
    compliance: list
    line_items: list
    media: dict | None = None
    language: str | None = None
    step_timings: dict
    ai_engine: str | None
    processed_at: datetime | None
    sha256: str


class FieldEdit(BaseModel):
    key: str = Field(min_length=1, max_length=60)
    value: str = Field(max_length=500)


class ReviewIn(BaseModel):
    fields: list[FieldEdit] = Field(max_length=60)
    reviewed: bool = True


class NoteIn(BaseModel):
    case_id: int
    title: str = Field(default="", max_length=120)
    text: str = Field(min_length=3, max_length=50_000)


class AskIn(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    case_id: int | None = None


class AnalyzeTextIn(BaseModel):
    text: str = Field(min_length=10, max_length=100_000)
