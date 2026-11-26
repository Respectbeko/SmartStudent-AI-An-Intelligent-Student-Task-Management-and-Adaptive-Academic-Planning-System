"""The `study_plan_generation` job (contract v0.5, decision 7).

`study-plans/generate` checks the request, stores a queued Job and answers
`202`; this job then runs after the response (FastAPI background task):

1. load the student's open tasks (all, or the chosen ones still open) and free times;
2. ask the AI service for advice (`/internal/v1/plan-advice`, at most
   AI_PLAN_ADVICE_TIMEOUT_SECONDS); any failure → plan without it;
3. place the sessions with `app.planner.schedule`, which enforces every rule;
4. save the plan as `proposed` (expires after PROPOSAL_TTL_HOURS) and mark the
   job `succeeded` with the plan's id as `result_id`.

No database transaction is open during the AI call. An unexpected error marks
the job `failed` with a student-readable message, so the app stops polling.
"""

import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai_client import AIClient, AIServiceError
from app.clock import Clock
from app.config import Settings
from app.models import (
    Availability,
    Job,
    JobStatus,
    StudyPlan,
    StudyPlanStatus,
    StudySession,
    Task,
    TaskStatus,
    UnscheduledTask,
)
from app.planner import FreeSlot, PlanAdvice, PlanTask, schedule
from app.schemas.availability import Weekday
from app.schemas.task import TaskResponse

logger = logging.getLogger(__name__)

JOB_TYPE = "study_plan_generation"
OPEN_STATUSES = (TaskStatus.TODO, TaskStatus.IN_PROGRESS)

PLAN_FAILED = "The study plan couldn't be made. Please try again."
NO_TASKS_LEFT = "None of the chosen tasks is open any more, so there is nothing to plan."
SUMMARY_WITHOUT_AI = (
    "Made without the AI assistant, which isn't available right now:"
    " tasks are planned by deadline, then priority."
)
SUMMARY_DEFAULT_ORDER = (
    "Planned by deadline, then priority, because the assistant's suggested order"
    " left more time unplanned."
)


@dataclass(frozen=True)
class PlanRequest:
    student_id: uuid.UUID
    start_date: date
    end_date: date
    daily_study_minutes: int | None
    task_ids: list[uuid.UUID] | None
    zone: ZoneInfo


def open_tasks_query(student_id: uuid.UUID, task_ids: list[uuid.UUID] | None = None):  # type: ignore[no-untyped-def]
    query = select(Task).where(Task.student_id == student_id, Task.status.in_(OPEN_STATUSES))
    if task_ids is not None:
        query = query.where(Task.id.in_(task_ids))
    return query


def _plan_task(task: Task) -> PlanTask:
    return PlanTask(
        id=task.id,
        title=task.title,
        due_at=task.due_at,
        due_date_only=task.due_date_only,
        priority=task.priority,
        estimated_minutes=task.estimated_minutes,
        created_at=task.created_at,
    )


def _advice_request(request: PlanRequest, tasks: list[Task], slots: list[Availability]) -> dict[str, object]:
    fields = (
        "id", "title", "course", "category", "priority", "status",
        "due_at", "due_date_only", "due_date", "estimated_minutes",
    )
    return {
        "start_date": request.start_date.isoformat(),
        "end_date": request.end_date.isoformat(),
        "daily_study_minutes": request.daily_study_minutes,
        "free_times": [
            {"day": Weekday.from_index(s.day_of_week).value, "start_time": s.start_time, "end_time": s.end_time}
            for s in slots
        ],
        "tasks": [
            TaskResponse.model_validate(task).model_dump(mode="json", include=set(fields)) for task in tasks
        ],
    }


def _finish(session: Session, job: Job, now: datetime, *, plan_id: uuid.UUID | None, error: str | None) -> None:
    job.status = JobStatus.SUCCEEDED if error is None else JobStatus.FAILED
    job.result_id = plan_id
    job.error_message = error
    job.updated_at = now


def run_study_plan_job(
    job_id: uuid.UUID,
    request: PlanRequest,
    *,
    open_session: Callable[[], Session],
    ai: AIClient,
    settings: Settings,
    clock: Clock,
) -> None:
    try:
        _run(job_id, request, open_session=open_session, ai=ai, settings=settings, clock=clock)
    except Exception:
        logger.exception("study plan job %s failed", job_id)
        with open_session() as session:
            job = session.get(Job, job_id)
            if job is not None and job.status in (JobStatus.QUEUED, JobStatus.RUNNING):
                _finish(session, job, clock(), plan_id=None, error=PLAN_FAILED)
                session.commit()


def _run(
    job_id: uuid.UUID,
    request: PlanRequest,
    *,
    open_session: Callable[[], Session],
    ai: AIClient,
    settings: Settings,
    clock: Clock,
) -> None:
    with open_session() as session:
        job = session.get(Job, job_id)
        if job is None or job.status is not JobStatus.QUEUED:
            return
        job.status = JobStatus.RUNNING
        job.updated_at = clock()
        tasks = list(session.scalars(open_tasks_query(request.student_id, request.task_ids)))
        slots = list(
            session.scalars(
                select(Availability)
                .where(Availability.student_id == request.student_id)
                .order_by(Availability.day_of_week, Availability.start_time)
            )
        )
        if not tasks:
            _finish(session, job, clock(), plan_id=None, error=NO_TASKS_LEFT)
            session.commit()
            return
        advice_request = _advice_request(request, tasks, slots)
        plan_tasks = [_plan_task(task) for task in tasks]
        free_slots = [
            FreeSlot(s.day_of_week, time.fromisoformat(s.start_time), time.fromisoformat(s.end_time))
            for s in slots
        ]
        # Ends the transaction: no connection is held while the AI works.
        session.commit()

    advice: PlanAdvice | None
    try:
        advice = ai.plan_advice(
            student_id=request.student_id,
            zone=request.zone,
            request=advice_request,
            known_ids={t.id for t in plan_tasks},
        )
    except AIServiceError:
        advice = None

    now = clock()
    result = schedule(
        plan_tasks,
        start_date=request.start_date,
        end_date=request.end_date,
        zone=request.zone,
        now=now,
        free_slots=free_slots,
        daily_limit=request.daily_study_minutes,
        advice=advice,
    )
    if advice is None:
        summary: str | None = SUMMARY_WITHOUT_AI
    elif result.followed_ai_order:
        summary = advice.summary
    else:
        summary = SUMMARY_DEFAULT_ORDER

    with open_session() as session:
        job = session.get(Job, job_id)
        # Gone (the student was deleted meanwhile), or already reported as failed
        # by `GET jobs/{id}` because it ran too long: the app was told it failed.
        if job is None or job.status is not JobStatus.RUNNING:
            return
        plan = StudyPlan(
            student_id=request.student_id,
            status=StudyPlanStatus.PROPOSED,
            start_date=request.start_date,
            end_date=request.end_date,
            daily_study_minutes=request.daily_study_minutes,
            timezone=request.zone.key or "UTC",
            summary=summary,
            used_ai=advice is not None,
            expires_at=now + timedelta(hours=settings.PROPOSAL_TTL_HOURS),
            created_at=now,
        )
        plan.sessions = [
            StudySession(
                task_id=s.task_id, title=s.title, start_at=s.start_at, end_at=s.end_at, rationale=s.rationale
            )
            for s in result.sessions
        ]
        plan.unscheduled = [
            UnscheduledTask(task_id=u.task_id, title=u.title, reason=u.reason, position=i)
            for i, u in enumerate(result.unscheduled)
        ]
        session.add(plan)
        session.flush()
        _finish(session, job, clock(), plan_id=plan.id, error=None)
        session.commit()
