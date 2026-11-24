from datetime import datetime
from typing import Optional, List
from uuid import UUID
from pydantic import BaseModel, EmailStr, Field, field_validator
from app.models import TaskPriority, TaskStatus

# --- Auth Schemas ---
class StudentCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(..., min_length=2, max_length=100)
    password: str = Field(..., min_length=8)

class StudentLogin(BaseModel):
    email: EmailStr
    password: str

class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"

class StudentResponse(BaseModel):
    id: UUID
    email: EmailStr
    full_name: str
    created_at: datetime

    class Config:
        from_attributes = True

# --- Task & Deadline Schemas ---
class TaskBase(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    course_name: Optional[str] = Field(None, max_length=100)
    deadline: Optional[datetime] = None
    estimated_minutes: int = Field(default=60, ge=5, le=1440)
    priority: TaskPriority = TaskPriority.MEDIUM

    @field_validator("deadline")
    @classmethod
    def ensure_utc(cls, v: Optional[datetime]) -> Optional[datetime]:
        if v is not None and v.tzinfo is None:
            raise ValueError("Timestamp must include timezone info (ISO-8601 UTC)")
        return v

class TaskCreate(TaskBase):
    pass

class TaskUpdate(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=255)
    description: Optional[str] = None
    course_name: Optional[str] = None
    deadline: Optional[datetime] = None
    estimated_minutes: Optional[int] = Field(None, ge=5, le=1440)
    priority: Optional[TaskPriority] = None
    status: Optional[TaskStatus] = None

class TaskResponse(TaskBase):
    id: UUID
    student_id: UUID
    status: TaskStatus
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True

# --- AI Proposed Tasks (v0.2 Contract) ---
class ProposedTaskResponse(TaskBase):
    id: UUID
    expires_at: datetime

    class Config:
        from_attributes = True

class ConfirmProposalsRequest(BaseModel):
    proposal_ids: List[UUID]

# --- Study Plan Schema (v0.2 Contract) ---
class UnscheduledTaskReason(BaseModel):
    task_id: UUID
    title: str
    reason: str

class ScheduledSession(BaseModel):
    task_id: UUID
    title: str
    start_time: datetime
    end_time: datetime

class StudyPlanResponse(BaseModel):
    sessions: List[ScheduledSession]
    unscheduled_tasks: List[UnscheduledTaskReason]
