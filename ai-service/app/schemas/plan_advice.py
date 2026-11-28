"""Sprint 3 planning advice (contract v0.5, decision 7).

The backend asks for advice on an open task list before it schedules the
sessions. What the AI returns is only advice: the backend's own scheduler
places the sessions and enforces the rules, and it plans without the AI when
this call fails.

Both sides treat the input as untrusted: the ids and the period are checked
here, so a malformed request is a 422 before any model or MCP call is made.
"""

import uuid
from datetime import date

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from app.schemas.common import TimeContextModel


class FreeTimeSlotInput(BaseModel):
    """One weekly free time, "Monday first" like the backend sends it."""

    model_config = ConfigDict(extra="ignore")

    day: str
    start_time: str
    end_time: str


class PlanTaskInput(BaseModel):
    """One task the advice may cover, as the backend sends it."""

    model_config = ConfigDict(extra="ignore")

    id: str
    title: str
    course: str | None = None
    category: str = "other"
    priority: str = "medium"
    status: str = "todo"
    due_at: str | None = None
    due_date_only: bool = False
    due_date: str | None = None
    estimated_minutes: int | None = None

    @field_validator("id")
    @classmethod
    def validate_id(cls, value: str) -> str:
        """The task id is a UUID; it is normalised to its canonical form."""

        value = value.strip()

        try:
            return str(uuid.UUID(value))
        except (ValueError, AttributeError):
            raise ValueError("id must be a UUID.") from None

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        value = value.strip()

        if not value:
            raise ValueError("title must not be empty.")

        return value


class PlanAdviceRequest(TimeContextModel):
    model_config = ConfigDict(extra="ignore")

    student_id: str
    start_date: date
    end_date: date
    # None: the student set no daily limit (the backend sends null then).
    daily_study_minutes: int | None = Field(default=None, ge=15, le=1440)
    free_times: list[FreeTimeSlotInput] | None = None
    tasks: list[PlanTaskInput] | None = None

    @field_validator("student_id")
    @classmethod
    def validate_student_id(cls, value: str) -> str:
        """The body must name the student the X-Student-ID header names."""

        value = value.strip()

        try:
            return str(uuid.UUID(value))
        except (ValueError, AttributeError):
            raise ValueError("student_id must be a UUID.") from None

    @model_validator(mode="after")
    def validate_period(self) -> "PlanAdviceRequest":
        if self.end_date < self.start_date:
            raise ValueError("end_date must not be before start_date.")

        return self


class TaskAdviceItem(BaseModel):
    """One suggested task: the id, the minutes, and why."""

    task_id: str
    minutes: int | None = Field(default=None, ge=15, le=1440)
    rationale: str | None = Field(default=None, max_length=300)


class PlanAdviceResponse(BaseModel):
    summary: str | None = Field(default=None, max_length=1000)
    tasks: list[TaskAdviceItem] = Field(default_factory=list)