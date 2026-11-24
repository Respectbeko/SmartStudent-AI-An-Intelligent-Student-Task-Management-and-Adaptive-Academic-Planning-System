from datetime import datetime, timedelta, timezone
from typing import List
from uuid import UUID
from zoneinfo import ZoneInfo
import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import Student, Task, ProposedTask, TaskCategory, TaskPriority
from app.schemas import (
    TaskCreate,
    TaskUpdate,
    TaskResponse,
    ExtractTasksRequest,
    ExtractTasksResponse,
    ConfirmProposalsRequest,
)
from app.security import get_current_student, get_request_timezone, normalize_date_only_deadline
from app.config import settings

router = APIRouter(prefix="/tasks", tags=["Tasks"])


@router.get("", response_model=List[TaskResponse])
def list_tasks(
    current_student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    return (
        db.query(Task)
        .filter(Task.student_id == current_student.id)
        .order_by(Task.due_at.asc().nulls_last(), Task.created_at.desc())
        .all()
    )


@router.post("", response_model=TaskResponse, status_code=status.HTTP_201_CREATED)
def create_task(
    payload: TaskCreate,
    tz: ZoneInfo = Depends(get_request_timezone),
    current_student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    due_at = payload.due_at
    due_date = payload.due_date

    if payload.due_date_only:
        due_at, due_date = normalize_date_only_deadline(tz, payload.due_date, payload.due_at)
    elif due_at is not None:
        due_at = due_at.astimezone(timezone.utc)
        due_date = None

    task = Task(
        student_id=current_student.id,
        title=payload.title,
        description=payload.description,
        course=payload.course,
        category=payload.category,
        priority=payload.priority,
        due_at=due_at,
        due_date_only=payload.due_date_only,
        due_date=due_date,
        estimated_minutes=payload.estimated_minutes,
    )
    db.add(task)
    db.commit()
    db.refresh(task)
    return task


@router.get("/{task_id}", response_model=TaskResponse)
def get_task(
    task_id: UUID,
    current_student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    task = db.query(Task).filter(Task.id == task_id, Task.student_id == current_student.id).first()
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    return task


@router.patch("/{task_id}", response_model=TaskResponse)
def update_task(
    task_id: UUID,
    payload: TaskUpdate,
    tz: ZoneInfo = Depends(get_request_timezone),
    current_student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    task = db.query(Task).filter(Task.id == task_id, Task.student_id == current_student.id).first()
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")

    update_data = payload.model_dump(exclude_unset=True)

    for field, value in update_data.items():
        setattr(task, field, value)

    if "due_at" in update_data and update_data["due_at"] is None and not update_data.get("due_date"):
        task.due_at = None
        task.due_date = None
        task.due_date_only = False
    elif task.due_date_only and (task.due_date or task.due_at):
        task.due_at, task.due_date = normalize_date_only_deadline(tz, task.due_date, task.due_at)
    elif task.due_at is not None:
        task.due_at = task.due_at.astimezone(timezone.utc)
        task.due_date_only = False
        task.due_date = None

    db.commit()
    db.refresh(task)
    return task


@router.delete("/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(
    task_id: UUID,
    current_student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    task = db.query(Task).filter(Task.id == task_id, Task.student_id == current_student.id).first()
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    db.delete(task)
    db.commit()


# --- AI Task Extraction & Confirmation ---
@router.post("/extract", response_model=ExtractTasksResponse)
async def extract_tasks(
    payload: ExtractTasksRequest,
    tz: ZoneInfo = Depends(get_request_timezone),
    current_student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    ai_payload = {
        "student_id": str(current_student.id),
        "message": payload.message,
        "timezone": str(tz),
        "current_time_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }
    try:
        async with httpx.AsyncClient(timeout=70.0) as client:
            resp = await client.post(
                f"{settings.AI_SERVICE_URL}/internal/v1/extract-tasks",
                json=ai_payload,
                headers={"X-Internal-API-Key": settings.INTERNAL_API_KEY},
            )
            resp.raise_for_status()
            ai_data = resp.json()
    except (httpx.RequestError, httpx.HTTPStatusError):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI service is currently unavailable",
        )

    saved_proposals = []
    expires_at = datetime.now(timezone.utc) + timedelta(hours=24)

    for item in ai_data.get("proposals", []):
        due_date_only = item.get("due_date_only", False)
        due_date = item.get("due_date")
        due_at = None

        if due_date_only and (due_date or item.get("due_at")):
            raw_dt = (
                datetime.fromisoformat(item["due_at"].replace("Z", "+00:00"))
                if item.get("due_at")
                else None
            )
            due_at, due_date = normalize_date_only_deadline(tz, due_date, raw_dt)
        elif item.get("due_at"):
            due_at = datetime.fromisoformat(item["due_at"].replace("Z", "+00:00")).astimezone(
                timezone.utc
            )

        raw_category = item.get("category") or "Other"
        category = (
            TaskCategory(raw_category)
            if raw_category in {c.value for c in TaskCategory}
            else TaskCategory.OTHER
        )

        raw_priority = (item.get("priority") or "medium").lower()
        priority = (
            TaskPriority(raw_priority)
            if raw_priority in {p.value for p in TaskPriority}
            else TaskPriority.MEDIUM
        )

        source_doc_id = UUID(item["source_document_id"]) if item.get("source_document_id") else None

        proposal = ProposedTask(
            student_id=current_student.id,
            title=item["title"],
            description=item.get("description"),
            course=item.get("course"),
            category=category,
            priority=priority,
            due_at=due_at,
            due_date_only=due_date_only,
            due_date=due_date if due_date_only else None,
            evidence=item.get("evidence"),
            source_document_id=source_doc_id,
            expires_at=expires_at,
        )
        db.add(proposal)
        saved_proposals.append(proposal)

    db.commit()
    for p in saved_proposals:
        db.refresh(p)

    return ExtractTasksResponse(
        proposals=saved_proposals,
        warnings=ai_data.get("warnings", []),
    )


@router.post("/proposals/confirm", response_model=List[TaskResponse], status_code=status.HTTP_201_CREATED)
def confirm_proposals(
    payload: ConfirmProposalsRequest,
    current_student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    """All-or-nothing confirmation of AI-proposed tasks."""
    now = datetime.now(timezone.utc)
    unique_ids = set(payload.proposal_ids)
    proposals = (
        db.query(ProposedTask)
        .filter(
            ProposedTask.id.in_(unique_ids),
            ProposedTask.student_id == current_student.id,
        )
        .all()
    )

    if len(proposals) != len(unique_ids):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="One or more proposals not found"
        )

    for p in proposals:
        if p.is_confirmed:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail=f"Proposal {p.id} already confirmed"
            )
        exp = p.expires_at if p.expires_at.tzinfo else p.expires_at.replace(tzinfo=timezone.utc)
        if exp < now:
            raise HTTPException(
                status_code=status.HTTP_410_GONE, detail=f"Proposal {p.id} has expired"
            )

    created_tasks = []
    for p in proposals:
        p.is_confirmed = True
        new_task = Task(
            student_id=current_student.id,
            title=p.title,
            description=p.description,
            course=p.course,
            category=p.category,
            priority=p.priority,
            due_at=p.due_at,
            due_date_only=p.due_date_only,
            due_date=p.due_date,
        )
        db.add(new_task)
        created_tasks.append(new_task)

    db.commit()
    for t in created_tasks:
        db.refresh(t)

    return created_tasks
