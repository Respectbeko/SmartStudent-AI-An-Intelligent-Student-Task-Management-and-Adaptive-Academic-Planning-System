from datetime import date, datetime
from typing import Annotated, Any, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.deadlines import ONLY_DATE_ONLY_HAS_A_DUE_DATE
from app.models import (
    ESTIMATED_MINUTES_MAX,
    ESTIMATED_MINUTES_MIN,
    TaskCategory,
    TaskPriority,
    TaskStatus,
)
from app.schemas.common import Course, Description, IsoDate, IsoDateTime, Title, reject_nulls


# Contract v0.5: optional; null means not estimated (the planner uses the priority).
EstimatedMinutes = Annotated[int, Field(ge=ESTIMATED_MINUTES_MIN, le=ESTIMATED_MINUTES_MAX)]


class TaskFields(BaseModel):
    """The editable task fields shared by TaskCreate and ConfirmedProposal."""

    title: Title
    description: Description = None
    course: Course = None
    due_at: IsoDateTime | None = None
    due_date_only: bool = False
    due_date: IsoDate | None = None
    priority: TaskPriority = TaskPriority.MEDIUM

    @model_validator(mode="after")
    def _deadline_shape(self) -> Self:
        if self.due_date_only and self.due_date is None and self.due_at is None:
            raise ValueError("A date-only deadline needs a date.")
        if not self.due_date_only and self.due_date is not None:
            raise ValueError(ONLY_DATE_ONLY_HAS_A_DUE_DATE)
        return self


class TaskCreate(TaskFields):
    """POST tasks. Only title is required; status always starts as todo."""

    category: TaskCategory = TaskCategory.OTHER
    estimated_minutes: EstimatedMinutes | None = None


class TaskUpdate(BaseModel):
    """PATCH tasks/{id}: only the fields that are sent change.

    `null` clears description, course, due_at, due_date and estimated_minutes. The deadline fields
    are combined with the stored deadline by `app.deadlines.apply_deadline_patch`.
    """

    title: Title | None = None
    description: Description = None
    course: Course = None
    due_at: IsoDateTime | None = None
    due_date_only: bool | None = None
    due_date: IsoDate | None = None
    priority: TaskPriority | None = None
    status: TaskStatus | None = None
    category: TaskCategory | None = None
    estimated_minutes: EstimatedMinutes | None = None

    @model_validator(mode="after")
    def _no_null_for_required_fields(self) -> Self:
        reject_nulls(
            self.__dict__,
            self.model_fields_set,
            ("title", "due_date_only", "priority", "status", "category"),
        )
        return self

    def changes(self) -> dict[str, Any]:
        """The sent fields, with explicit nulls kept."""
        return self.model_dump(exclude_unset=True)


class TaskResponse(BaseModel):
    """Task, as returned by every tasks endpoint."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    description: str | None
    course: str | None
    due_at: datetime | None
    due_date_only: bool
    due_date: date | None
    priority: TaskPriority
    status: TaskStatus
    category: TaskCategory
    estimated_minutes: int | None
    created_at: datetime
    updated_at: datetime
