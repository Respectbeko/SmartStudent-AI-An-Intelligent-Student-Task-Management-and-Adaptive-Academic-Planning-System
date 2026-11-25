from datetime import date, datetime
from typing import Annotated, Any, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.deadlines import ONLY_DATE_ONLY_HAS_A_DUE_DATE
from app.models import ESTIMATED_MINUTES_DEFAULT, TaskCategory, TaskPriority, TaskStatus
from app.schemas.common import Course, Description, IsoDate, IsoDateTime, Title, reject_nulls


EstimatedMinutes = Annotated[int, Field(ge=5, le=1440)]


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
    # For the study planner; not in the contract yet, so the app doesn't send it.
    estimated_minutes: EstimatedMinutes = ESTIMATED_MINUTES_DEFAULT


class TaskUpdate(BaseModel):
    """PATCH tasks/{id}: only the fields that are sent change.

    `null` clears description, course, due_at and due_date. The deadline fields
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
            ("title", "due_date_only", "priority", "status", "category", "estimated_minutes"),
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
    estimated_minutes: int
    created_at: datetime
    updated_at: datetime
