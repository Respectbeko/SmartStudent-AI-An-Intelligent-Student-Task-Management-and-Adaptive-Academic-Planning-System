from datetime import datetime, timezone
from typing import Optional, List
from uuid import UUID
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_serializer, model_validator
from app.models import TaskPriority, TaskStatus, TaskCategory


def serialize_utc(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


# --- Auth Schemas ---
class StudentCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(..., min_length=2, max_length=100)
    password: str = Field(..., min_length=8, max_length=128)


class StudentLogin(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int = 86400


class StudentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: EmailStr
    full_name: str
    created_at: datetime

    @field_serializer("created_at")
    def _ser_created(self, v: datetime) -> str:
        return serialize_utc(v)


# --- Task & Deadline Schemas (API Contract v0.4) ---
class TaskCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    course: Optional[str] = Field(None, max_length=100)
    category: TaskCategory = TaskCategory.OTHER
    priority: TaskPriority = TaskPriority.MEDIUM
    due_at: Optional[datetime] = None
    due_date_only: bool = False
    due_date: Optional[str] = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    estimated_minutes: int = Field(default=60, ge=5, le=1440)

    @model_validator(mode="after")
    def validate_deadline_fields(self):
        if self.due_date_only and not (self.due_date or self.due_at):
            raise ValueError("due_date (YYYY-MM-DD) or due_at is required when due_date_only is true")
        if self.due_at is not None and self.due_at.tzinfo is None:
            raise ValueError("due_at must include a timezone offset (ISO-8601 UTC)")
        return self


class TaskUpdate(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=255)
    description: Optional[str] = None
    course: Optional[str] = None
    category: Optional[TaskCategory] = None
    priority: Optional[TaskPriority] = None
    status: Optional[TaskStatus] = None
    due_at: Optional[datetime] = None
    due_date_only: Optional[bool] = None
    due_date: Optional[str] = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    estimated_minutes: Optional[int] = Field(None, ge=5, le=1440)

    @model_validator(mode="after")
    def validate_patch_dates(self):
        if self.due_at is not None and self.due_at.tzinfo is None:
            raise ValueError("due_at must include a timezone offset (ISO-8601 UTC)")
        return self


class TaskResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    student_id: UUID
    title: str
    description: Optional[str]
    course: Optional[str]
    category: TaskCategory
    priority: TaskPriority
    status: TaskStatus
    due_at: Optional[datetime]
    due_date_only: bool
    due_date: Optional[str]
    estimated_minutes: int
    created_at: datetime
    updated_at: datetime

    @field_serializer("due_at", "created_at", "updated_at")
    def _ser_dt(self, v: Optional[datetime]) -> Optional[str]:
        return serialize_utc(v)


# --- AI Extraction & Proposals ---
class ExtractTasksRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)


class ProposedTaskResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    description: Optional[str]
    course: Optional[str]
    category: TaskCategory
    priority: TaskPriority
    due_at: Optional[datetime]
    due_date_only: bool
    due_date: Optional[str]
    evidence: Optional[str]
    source_document_id: Optional[UUID]
    expires_at: datetime

    @field_serializer("due_at", "expires_at")
    def _ser_dt(self, v: Optional[datetime]) -> Optional[str]:
        return serialize_utc(v)


class ExtractTasksResponse(BaseModel):
    proposals: List[ProposedTaskResponse]
    warnings: List[str] = []


class ConfirmProposalsRequest(BaseModel):
    proposal_ids: List[UUID] = Field(..., min_length=1)
