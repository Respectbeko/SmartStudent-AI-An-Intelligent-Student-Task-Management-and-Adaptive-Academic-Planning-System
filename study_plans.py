from datetime import datetime, timedelta, timezone, time, date
from typing import List, Optional, Callable
from uuid import UUID
from zoneinfo import ZoneInfo
import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy.orm import Session, joinedload

from app.database import SessionLocal, get_db
from app.models import (
    Student,
    Task,
    TaskStatus,
    TaskPriority,
    Availability,
    Job,
    JobStatus,
    StudyPlan,
    StudySession,
    UnscheduledTask,
)
from app.schemas import (
    StudyPlanGenerateRequest,
    StudyPlanResponse,
    StudySessionResponse,
    StudySessionUpdate,
    JobResponse,
)
from app.security import get_current_student, get_request_timezone
from app.config import settings

router = APIRouter(prefix="/study-plans", tags=["Study Plans"])

PRIORITY_WEIGHT = {
    TaskPriority.HIGH: 0,
    TaskPriority.MEDIUM: 1,
    TaskPriority.LOW: 2,
}


def _generate_fallback_schedule(
    tasks: List[Task],
    availabilities: List[Availability],
    start_date: date,
    end_date: date,
    daily_study_minutes: int,
    tz: ZoneInfo,
) -> tuple[list[dict], list[dict], str]:
    """
    Deterministic priority + earliest-deadline-first scheduler.
    Respects weekly availability slots (if set) and daily_study_minutes cap,
    and populates unscheduled tasks with human-readable reasons.
    """
    # Sort open tasks by earliest deadline first, then priority (high -> medium -> low)
    sorted_tasks = sorted(
        tasks,
        key=lambda t: (
            t.due_at.replace(tzinfo=timezone.utc) if t.due_at and t.due_at.tzinfo is None else (t.due_at or datetime.max.replace(tzinfo=timezone.utc)),
            PRIORITY_WEIGHT.get(t.priority, 1),
        ),
    )

    remaining_effort = {str(t.id): max(15, t.estimated_minutes) for t in sorted_tasks}
    task_map = {str(t.id): t for t in sorted_tasks}

    # Build daily available windows per day in [start_date, end_date]
    avail_by_weekday: dict[int, list[tuple[time, time]]] = {}
    for slot in availabilities:
        sh, sm = map(int, slot.start_time.split(":"))
        eh, em = map(int, slot.end_time.split(":"))
        avail_by_weekday.setdefault(slot.day_of_week, []).append((time(sh, sm), time(eh, em)))

    sessions_out: list[dict] = []
    num_days = (end_date - start_date).days + 1

    for day_offset in range(num_days):
        current_day = start_date + timedelta(days=day_offset)
        day_budget = daily_study_minutes
        weekday = current_day.weekday()

        # Determine time windows for current_day (default 18:00 local time if no availability set)
        day_windows = avail_by_weekday.get(weekday)
        if availabilities and not day_windows:
            continue  # Student explicitly marked no availability on this weekday
        if not day_windows:
            day_windows = [(time(18, 0), time(23, 59))]

        for win_start, win_end in sorted(day_windows):
            if day_budget <= 0:
                break
            cursor_local = datetime.combine(current_day, win_start, tzinfo=tz)
            limit_local = datetime.combine(current_day, win_end, tzinfo=tz)

            for t in sorted_tasks:
                tid = str(t.id)
                if remaining_effort[tid] <= 0 or day_budget <= 0:
                    continue

                # Skip days after the task's deadline
                if t.due_at:
                    due_utc = t.due_at if t.due_at.tzinfo else t.due_at.replace(tzinfo=timezone.utc)
                    if cursor_local.astimezone(timezone.utc) >= due_utc:
                        continue

                window_free_mins = int((limit_local - cursor_local).total_seconds() // 60)
                if window_free_mins < 15:
                    break

                alloc = min(remaining_effort[tid], day_budget, window_free_mins)
                session_end_local = cursor_local + timedelta(minutes=alloc)

                sessions_out.append(
                    {
                        "task_id": t.id,
                        "task_title": t.title,
                        "course": t.course,
                        "session_date": current_day.isoformat(),
                        "start_at": cursor_local.astimezone(timezone.utc),
                        "end_at": session_end_local.astimezone(timezone.utc),
                        "duration_minutes": alloc,
                        "notes": f"Focus block for {t.title}",
                    }
                )

                remaining_effort[tid] -= alloc
                day_budget -= alloc
                cursor_local = session_end_local

    # Collect unscheduled tasks with descriptive free-text reasons
    unscheduled_out: list[dict] = []
    total_possible_minutes = num_days * daily_study_minutes
    for t in sorted_tasks:
        tid = str(t.id)
        rem = remaining_effort[tid]
        if rem > 0:
            if t.estimated_minutes > total_possible_minutes:
                reason = (
                    f"Task requires {t.estimated_minutes} minutes, which exceeds total available "
                    f"study capacity ({total_possible_minutes} minutes) in the selected date range."
                )
            elif t.due_at and (t.due_at if t.due_at.tzinfo else t.due_at.replace(tzinfo=timezone.utc)).date() < start_date:
                reason = "Task deadline is already before the selected study plan start date."
            else:
                reason = (
                    f"Insufficient available study time before the task deadline "
                    f"({rem} of {t.estimated_minutes} minutes could not be scheduled)."
                )
            unscheduled_out.append(
                {
                    "task_id": t.id,
                    "task_title": t.title,
                    "remaining_minutes": rem,
                    "reason": reason,
                }
            )

    summary = (
        f"Scheduled {len(sessions_out)} study session(s) between {start_date.isoformat()} "
        f"and {end_date.isoformat()} ({len(unscheduled_out)} unscheduled)."
    )
    return sessions_out, unscheduled_out, summary


async def run_study_plan_job(
    job_id: UUID,
    student_id: UUID,
    payload: StudyPlanGenerateRequest,
    tz_name: str,
    session_factory: Callable[[], Session] = SessionLocal,
):
    db = session_factory()
    try:
        job = db.query(Job).filter(Job.id == job_id).first()
        if not job:
            return
        job.status = JobStatus.RUNNING
        db.commit()

        tz = ZoneInfo(tz_name)
        start_d = datetime.strptime(payload.start_date, "%Y-%m-%d").date()
        end_d = datetime.strptime(payload.end_date, "%Y-%m-%d").date()

        # Fetch target tasks (specific task_ids or all open tasks if task_ids is None)
        task_query = db.query(Task).filter(Task.student_id == student_id)
        if payload.task_ids is not None:
            task_query = task_query.filter(Task.id.in_(payload.task_ids))
        else:
            task_query = task_query.filter(
                Task.status.in_([TaskStatus.PENDING, TaskStatus.IN_PROGRESS])
            )
        tasks = task_query.all()

        availabilities = (
            db.query(Availability).filter(Availability.student_id == student_id).all()
        )

        # Attempt AI service study plan generation first
        ai_sessions = None
        ai_unscheduled = None
        summary = None

        ai_request = {
            "student_id": str(student_id),
            "start_date": payload.start_date,
            "end_date": payload.end_date,
            "daily_study_minutes": payload.daily_study_minutes,
            "timezone": tz_name,
            "current_time_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "tasks": [
                {
                    "id": str(t.id),
                    "title": t.title,
                    "course": t.course,
                    "category": t.category.value,
                    "priority": t.priority.value,
                    "due_at": t.due_at.isoformat().replace("+00:00", "Z") if t.due_at else None,
                    "estimated_minutes": t.estimated_minutes,
                }
                for t in tasks
            ],
            "availability": [
                {
                    "day_of_week": a.day_of_week,
                    "start_time": a.start_time,
                    "end_time": a.end_time,
                }
                for a in availabilities
            ],
        }

        try:
            async with httpx.AsyncClient(timeout=240.0) as client:
                resp = await client.post(
                    f"{settings.AI_SERVICE_URL}/internal/v1/study-plans/generate",
                    json=ai_request,
                    headers={"X-Internal-API-Key": settings.INTERNAL_API_KEY},
                )
                resp.raise_for_status()
                ai_data = resp.json()
                ai_sessions = ai_data.get("sessions", [])
                ai_unscheduled = ai_data.get("unscheduled", [])
                summary = ai_data.get("summary")
        except (httpx.RequestError, httpx.HTTPStatusError, ValueError):
            # Fallback to deterministic local scheduler when AI service is offline/unreachable
            ai_sessions, ai_unscheduled, summary = _generate_fallback_schedule(
                tasks=tasks,
                availabilities=availabilities,
                start_date=start_d,
                end_date=end_d,
                daily_study_minutes=payload.daily_study_minutes,
                tz=tz,
            )

        # Persist StudyPlan, StudySessions, and UnscheduledTasks
        plan = StudyPlan(
            student_id=student_id,
            start_date=payload.start_date,
            end_date=payload.end_date,
            daily_study_minutes=payload.daily_study_minutes,
            summary=summary,
        )
        db.add(plan)
        db.flush()

        for s in ai_sessions:
            start_dt = (
                s["start_at"]
                if isinstance(s["start_at"], datetime)
                else datetime.fromisoformat(s["start_at"].replace("Z", "+00:00")).astimezone(timezone.utc)
            )
            end_dt = (
                s["end_at"]
                if isinstance(s["end_at"], datetime)
                else datetime.fromisoformat(s["end_at"].replace("Z", "+00:00")).astimezone(timezone.utc)
            )
            raw_tid = s.get("task_id")
            tid_uuid = raw_tid if isinstance(raw_tid, UUID) else (UUID(str(raw_tid)) if raw_tid else None)

            db.add(
                StudySession(
                    study_plan_id=plan.id,
                    task_id=tid_uuid,
                    task_title=s["task_title"],
                    course=s.get("course"),
                    session_date=s["session_date"],
                    start_at=start_dt,
                    end_at=end_dt,
                    duration_minutes=s["duration_minutes"],
                    notes=s.get("notes"),
                )
            )

        for u in ai_unscheduled:
            raw_tid = u.get("task_id")
            tid_uuid = raw_tid if isinstance(raw_tid, UUID) else (UUID(str(raw_tid)) if raw_tid else None)
            db.add(
                UnscheduledTask(
                    study_plan_id=plan.id,
                    task_id=tid_uuid,
                    task_title=u["task_title"],
                    remaining_minutes=u.get("remaining_minutes", 0),
                    reason=u.get("reason"),  # Nullable free text
                )
            )

        job.status = JobStatus.SUCCEEDED
        job.result_id = plan.id
        db.commit()

    except Exception as exc:
        db.rollback()
        failed_job = db.query(Job).filter(Job.id == job_id).first()
        if failed_job:
            failed_job.status = JobStatus.FAILED
            failed_job.error_message = str(exc)
            db.commit()
    finally:
        db.close()


@router.post("/generate", response_model=JobResponse, status_code=status.HTTP_202_ACCEPTED)
def generate_study_plan(
    payload: StudyPlanGenerateRequest,
    background_tasks: BackgroundTasks,
    tz: ZoneInfo = Depends(get_request_timezone),
    current_student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    """Queues asynchronous study-plan generation and immediately returns 202 with a Job ID."""
    if payload.task_ids is not None:
        owned_count = (
            db.query(Task)
            .filter(Task.id.in_(payload.task_ids), Task.student_id == current_student.id)
            .count()
        )
        if owned_count != len(set(payload.task_ids)):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="One or more task_ids were not found",
            )

    job = Job(
        student_id=current_student.id,
        type="study_plan_generation",
        status=JobStatus.QUEUED,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    # Pass the active session bind factory so both production PostgreSQL and pytest SQLite work seamlessly
    bound_session_factory = lambda: Session(bind=db.get_bind())
    background_tasks.add_task(
        run_study_plan_job,
        job_id=job.id,
        student_id=current_student.id,
        payload=payload,
        tz_name=str(tz),
        session_factory=bound_session_factory,
    )
    return job


@router.get("", response_model=List[StudyPlanResponse])
def list_study_plans(
    current_student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    return (
        db.query(StudyPlan)
        .options(joinedload(StudyPlan.sessions), joinedload(StudyPlan.unscheduled))
        .filter(StudyPlan.student_id == current_student.id)
        .order_by(StudyPlan.created_at.desc())
        .all()
    )


@router.get("/{plan_id}", response_model=StudyPlanResponse)
def get_study_plan(
    plan_id: UUID,
    current_student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    plan = (
        db.query(StudyPlan)
        .options(joinedload(StudyPlan.sessions), joinedload(StudyPlan.unscheduled))
        .filter(StudyPlan.id == plan_id, StudyPlan.student_id == current_student.id)
        .first()
    )
    if not plan:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Study plan not found")
    return plan


@router.patch("/sessions/{session_id}", response_model=StudySessionResponse)
def update_study_session(
    session_id: UUID,
    payload: StudySessionUpdate,
    current_student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    session = (
        db.query(StudySession)
        .join(StudyPlan, StudySession.study_plan_id == StudyPlan.id)
        .filter(StudySession.id == session_id, StudyPlan.student_id == current_student.id)
        .first()
    )
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Study session not found")

    session.is_completed = payload.is_completed
    db.commit()
    db.refresh(session)
    return session
