"""Study plans and jobs (contract "Study plans" v0.5 and "Jobs" v0.4)."""

from datetime import date, datetime
from typing import Annotated, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models import JobStatus, StudyPlanStatus
from app.schemas.common import IsoDate

PLAN_DAYS_MAX = 14
DAILY_MINUTES_MIN = 30
DAILY_MINUTES_MAX = 720
PLAN_TASKS_MAX = 100


class StudyPlanGenerateRequest(BaseModel):
    """POST study-plans/generate. "Today or later" needs the request's zone, so
    the router checks it."""

    start_date: IsoDate
    end_date: IsoDate
    # null or left out: no daily limit beyond the free times.
    daily_study_minutes: Annotated[int, Field(ge=DAILY_MINUTES_MIN, le=DAILY_MINUTES_MAX)] | None = None
    # null or left out: all open tasks.
    task_ids: Annotated[list[UUID], Field(min_length=1, max_length=PLAN_TASKS_MAX)] | None = None

    @model_validator(mode="after")
    def _period(self) -> Self:
        if self.end_date < self.start_date:
            raise ValueError("The end date must be on or after the start date.")
        if (self.end_date - self.start_date).days + 1 > PLAN_DAYS_MAX:
            raise ValueError(f"A study plan can cover at most {PLAN_DAYS_MAX} days.")
        if self.task_ids is not None:
            # A repeated id plans the task once.
            self.task_ids = list(dict.fromkeys(self.task_ids))
        return self


class StudySessionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    task_id: UUID | None
    title: str
    start_at: datetime
    end_at: datetime
    rationale: str | None


class UnscheduledTaskResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    task_id: UUID
    title: str
    reason: str | None


class StudyPlanResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    status: StudyPlanStatus
    created_at: datetime
    start_date: date
    end_date: date
    summary: str | None
    sessions: list[StudySessionResponse]
    unscheduled: list[UnscheduledTaskResponse]


class JobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    type: str
    status: JobStatus
    result_id: UUID | None
    error_message: str | None
    created_at: datetime
    updated_at: datetime
