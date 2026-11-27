"""Study plans and jobs (contract "Study plans" v0.5, "Jobs" v0.4).

**The AI proposes, the student decides.** `generate` only starts a job; the job
saves a `proposed` plan, which changes nothing until the student confirms it.
Every query is scoped to the signed-in student: another student's plan or job
is answered like a missing one (`404`).
"""

import uuid
from datetime import datetime, timedelta

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Response, status
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.ai_client import AI
from app.clock import AppClock
from app.config import Settings
from app.database import DbSession
from app.models import Job, JobStatus, StudyPlan, StudyPlanStatus, Student, Task
from app.schemas import JobResponse, StudyPlanGenerateRequest, StudyPlanResponse
from app.security import AppSettings, CurrentStudent
from app.study_planning import JOB_TYPE, OPEN_STATUSES, PLAN_FAILED, PlanRequest, open_tasks_query, run_study_plan_job
from app.task_extraction import EXTRACTION_FAILED
from app.task_extraction import JOB_TYPE as EXTRACTION_JOB
from app.timezones import RequestZone

router = APIRouter(prefix="/study-plans", tags=["Study plans"])
jobs_router = APIRouter(prefix="/jobs", tags=["Jobs"])

PLAN_NOT_FOUND = "This study plan doesn't exist or was discarded."
NO_CURRENT_PLAN = "You don't have a saved study plan yet."
PLAN_EXPIRED = "This suggested plan has expired. Make a new one."
PLAN_ALREADY_SAVED = "This study plan is already saved."
PLAN_SAVED_MEANWHILE = "Another study plan was saved at the same moment. Please try again."
CONFIRMED_PLAN_CANT_BE_DISCARDED = "Your saved study plan can't be discarded. Make a new plan to replace it."
JOB_NOT_FOUND = "This job doesn't exist or has expired."
START_IN_THE_PAST = "The start date can't be in the past."
NO_OPEN_TASKS = "You have no open tasks to plan. Add a task first."
CHOSEN_TASK_MISSING = "A chosen task doesn't exist any more. Choose the tasks again."
CHOSEN_TASK_DONE = "A chosen task is already done. Choose only open tasks."


def _parse_id(raw: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(raw)
    except ValueError:
        return None


def _plan_query(student: Student):  # type: ignore[no-untyped-def]
    return (
        select(StudyPlan)
        .where(StudyPlan.student_id == student.id)
        .options(selectinload(StudyPlan.sessions), selectinload(StudyPlan.unscheduled))
    )


def _own_plan(db: DbSession, student: Student, plan_id: str, *, for_update: bool = False) -> StudyPlan:
    parsed = _parse_id(plan_id)
    plan = None
    if parsed is not None:
        query = _plan_query(student).where(StudyPlan.id == parsed)
        if for_update:
            query = query.with_for_update()
        plan = db.scalar(query)
    if plan is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=PLAN_NOT_FOUND)
    return plan


def _is_expired(plan: StudyPlan, now: datetime) -> bool:
    return plan.status is StudyPlanStatus.PROPOSED and plan.expires_at <= now


def _check_tasks(db: DbSession, student: Student, task_ids: list[uuid.UUID] | None) -> None:
    if task_ids is None:
        count = db.scalar(select(func.count()).select_from(open_tasks_query(student.id).subquery()))
        if not count:
            raise HTTPException(422, detail=NO_OPEN_TASKS)
        return
    found = db.execute(
        select(Task.id, Task.status).where(Task.student_id == student.id, Task.id.in_(task_ids))
    ).all()
    if len(found) != len(task_ids):
        raise HTTPException(422, detail=CHOSEN_TASK_MISSING)
    if any(task_status not in OPEN_STATUSES for _, task_status in found):
        raise HTTPException(422, detail=CHOSEN_TASK_DONE)


def _clean_up(db: DbSession, student: Student, now: datetime, settings: Settings) -> None:
    """Removes old finished jobs, and proposals that expired a while ago (until
    then they answer 410, so the app can say "expired" rather than "not found")."""
    db.execute(
        delete(StudyPlan).where(
            StudyPlan.student_id == student.id,
            StudyPlan.status == StudyPlanStatus.PROPOSED,
            StudyPlan.expires_at <= now - timedelta(hours=settings.PROPOSAL_TTL_HOURS),
        )
    )
    db.execute(
        delete(Job).where(
            Job.student_id == student.id,
            Job.status.in_((JobStatus.SUCCEEDED, JobStatus.FAILED)),
            Job.updated_at <= now - timedelta(hours=settings.JOB_TTL_HOURS),
        )
    )


@router.post("/generate", response_model=JobResponse, status_code=status.HTTP_202_ACCEPTED)
def generate_study_plan(
    payload: StudyPlanGenerateRequest,
    request: Request,
    background: BackgroundTasks,
    zone: RequestZone,
    student: CurrentStudent,
    db: DbSession,
    ai: AI,
    settings: AppSettings,
    clock: AppClock,
) -> Job:
    """Starts planning and answers `202` with a job to poll. The AI being down
    is no error: the backend then plans with its own rules."""
    now = clock()
    if payload.start_date < now.astimezone(zone).date():
        raise HTTPException(422, detail=START_IN_THE_PAST)
    _check_tasks(db, student, payload.task_ids)

    _clean_up(db, student, now, settings)
    job = Job(student_id=student.id, type=JOB_TYPE, status=JobStatus.QUEUED, created_at=now, updated_at=now)
    db.add(job)
    db.commit()

    background.add_task(
        run_study_plan_job,
        job.id,
        PlanRequest(
            student_id=student.id,
            start_date=payload.start_date,
            end_date=payload.end_date,
            daily_study_minutes=payload.daily_study_minutes,
            task_ids=payload.task_ids,
            zone=zone,
        ),
        open_session=request.app.state.open_session,
        ai=ai,
        settings=settings,
        clock=clock,
    )
    return job


# Declared before /{plan_id}, so "current" isn't taken for an id.
@router.get("/current", response_model=StudyPlanResponse)
def get_current_plan(student: CurrentStudent, db: DbSession) -> StudyPlan:
    """The confirmed plan in effect; never a proposed one."""
    plan = db.scalar(_plan_query(student).where(StudyPlan.status == StudyPlanStatus.CONFIRMED))
    if plan is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NO_CURRENT_PLAN)
    return plan


@router.get("/{plan_id}", response_model=StudyPlanResponse)
def get_plan(plan_id: str, student: CurrentStudent, db: DbSession, clock: AppClock) -> StudyPlan:
    plan = _own_plan(db, student, plan_id)
    if _is_expired(plan, clock()):
        raise HTTPException(status.HTTP_410_GONE, detail=PLAN_EXPIRED)
    return plan


@router.post("/{plan_id}/confirm", response_model=StudyPlanResponse)
def confirm_plan(plan_id: str, student: CurrentStudent, db: DbSession, clock: AppClock) -> StudyPlan:
    """Makes a proposed plan the student's plan, replacing the confirmed one.
    `404` > `409` already confirmed > `410` expired, like task proposals."""
    plan = _own_plan(db, student, plan_id, for_update=True)
    now = clock()
    if plan.status is StudyPlanStatus.CONFIRMED:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=PLAN_ALREADY_SAVED)
    if _is_expired(plan, now):
        raise HTTPException(status.HTTP_410_GONE, detail=PLAN_EXPIRED)

    # The old plan isn't kept: the app never shows it, and its sessions go with it.
    db.execute(
        delete(StudyPlan).where(
            StudyPlan.student_id == student.id,
            StudyPlan.status == StudyPlanStatus.CONFIRMED,
            StudyPlan.id != plan.id,
        )
    )
    plan.status = StudyPlanStatus.CONFIRMED
    plan.confirmed_at = now
    try:
        db.commit()
    except IntegrityError:
        # Another confirm won the one-confirmed-plan index at the same moment.
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, detail=PLAN_SAVED_MEANWHILE) from None
    return plan


@router.delete("/{plan_id}", status_code=status.HTTP_204_NO_CONTENT)
def discard_plan(plan_id: str, student: CurrentStudent, db: DbSession) -> Response:
    """Discards a proposed plan (also an expired one). `404` when it's gone
    already, which the app treats as done; `409` for the confirmed plan."""
    plan = _own_plan(db, student, plan_id, for_update=True)
    if plan.status is StudyPlanStatus.CONFIRMED:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=CONFIRMED_PLAN_CANT_BE_DISCARDED)
    db.delete(plan)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _stale_after(job: Job, settings: Settings) -> tuple[timedelta, str]:
    """How long a job may stay queued or running, and the message when it took longer."""
    if job.type == EXTRACTION_JOB:
        # The AI may take AI_DOCUMENT_EXTRACT_TIMEOUT_SECONDS for a document.
        minutes = max(settings.JOB_STALE_MINUTES, settings.AI_DOCUMENT_EXTRACT_TIMEOUT_SECONDS / 60 + 5)
        return timedelta(minutes=minutes), EXTRACTION_FAILED
    return timedelta(minutes=settings.JOB_STALE_MINUTES), PLAN_FAILED


@jobs_router.get("/{job_id}", response_model=JobResponse)
def get_job(job_id: str, student: CurrentStudent, db: DbSession, settings: AppSettings, clock: AppClock) -> Job:
    """`404` for an unknown, another student's, or finished-and-expired job.

    A job still queued or running after JOB_STALE_MINUTES (a document
    extraction: its AI timeout plus 5 minutes), e.g. because the server
    restarted while it ran, is reported as failed, so the app stops waiting."""
    parsed = _parse_id(job_id)
    job = None
    if parsed is not None:
        job = db.scalar(select(Job).where(Job.id == parsed, Job.student_id == student.id))
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=JOB_NOT_FOUND)
    now = clock()
    finished = job.status in (JobStatus.SUCCEEDED, JobStatus.FAILED)
    if finished and job.updated_at <= now - timedelta(hours=settings.JOB_TTL_HOURS):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=JOB_NOT_FOUND)
    stale_after, stale_message = _stale_after(job, settings)
    if not finished and job.updated_at <= now - stale_after:
        job.status = JobStatus.FAILED
        job.error_message = stale_message
        job.updated_at = now
        db.commit()
    return job
