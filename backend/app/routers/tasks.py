"""Tasks and AI-proposed tasks (contract "Tasks" and "AI-proposed tasks", v0.4).

Every query is scoped to the signed-in student: another student's task or
proposal is answered exactly like a missing one (`404`).
"""

import uuid
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response, status
from sqlalchemy import select

from app.ai_client import AI, AIServiceError, ExtractedTask
from app.database import DbSession
from app.deadlines import Deadline, DeadlineError, apply_deadline_patch, resolve_deadline
from app.models import Document, DocumentStatus, ProposedTask, Student, Task, TaskStatus
from app.schemas import (
    ConfirmProposalsRequest,
    ProposedTaskResponse,
    TaskCreate,
    TaskExtractRequest,
    TaskExtractResponse,
    TaskResponse,
    TaskUpdate,
)
from app.security import AppSettings, CurrentStudent
from app.timezones import RequestZone

router = APIRouter(prefix="/tasks", tags=["Tasks"])

TASK_NOT_FOUND = "This task doesn't exist or was deleted."
DOCUMENT_NOT_FOUND = "This document doesn't exist or was deleted."
DOCUMENT_PROCESSING = "This document is still being processed. Try again when it's ready."
DOCUMENT_FAILED = "This document couldn't be processed, so no tasks can be found in it."
DOCUMENTS_NOT_AVAILABLE = "Finding tasks in documents isn't available yet."
PROPOSAL_NOT_FOUND = "A suggested task doesn't exist any more. Ask the assistant again."
PROPOSAL_ALREADY_ADDED = "A suggested task was already added to your tasks."
PROPOSAL_EXPIRED = "These suggestions have expired. Ask the assistant again."


def _parse_id(raw: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(raw)
    except ValueError:
        return None


def _own_task(db: DbSession, student: Student, task_id: str) -> Task:
    # A malformed id is a 404 like any unknown id, not a 422.
    parsed = _parse_id(task_id)
    task = None
    if parsed is not None:
        task = db.scalar(select(Task).where(Task.id == parsed, Task.student_id == student.id))
    if task is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=TASK_NOT_FOUND)
    return task


def new_proposal(student_id: uuid.UUID, found: ExtractedTask, expires_at: datetime) -> ProposedTask:
    """A stored proposal for a task the AI found (tasks/extract and chat)."""
    proposal = ProposedTask(
        student_id=student_id,
        title=found.title,
        description=found.description,
        course=found.course,
        priority=found.priority,
        category=found.category,
        evidence=found.evidence,
        # Set only for tasks found in a document (Sprint 4), never taken from the AI.
        source_document_id=None,
        expires_at=expires_at,
    )
    proposal.due_at = found.deadline.due_at
    proposal.due_date_only = found.deadline.due_date_only
    proposal.due_date = found.deadline.due_date
    return proposal


def _invalid(error: DeadlineError) -> HTTPException:
    return HTTPException(422, detail=str(error))


def _apply_deadline(target: Task, deadline: Deadline) -> None:
    target.due_at = deadline.due_at
    target.due_date_only = deadline.due_date_only
    target.due_date = deadline.due_date


@router.get("", response_model=list[TaskResponse])
def list_tasks(
    student: CurrentStudent,
    db: DbSession,
    status_filter: Annotated[TaskStatus | None, Query(alias="status")] = None,
    course: str | None = None,
) -> list[Task]:
    """All of the student's tasks (no pagination for the MVP), by deadline,
    tasks without one last."""
    query = select(Task).where(Task.student_id == student.id)
    if status_filter is not None:
        query = query.where(Task.status == status_filter)
    if course is not None and course.strip():
        query = query.where(Task.course == course.strip())
    query = query.order_by(Task.due_at.asc().nulls_last(), Task.created_at.asc(), Task.id.asc())
    return list(db.scalars(query))


@router.post("", response_model=TaskResponse, status_code=status.HTTP_201_CREATED)
def create_task(payload: TaskCreate, zone: RequestZone, student: CurrentStudent, db: DbSession) -> Task:
    try:
        deadline = resolve_deadline(payload.due_at, payload.due_date_only, payload.due_date, zone)
    except DeadlineError as error:
        raise _invalid(error) from None
    task = Task(
        student_id=student.id,
        title=payload.title,
        description=payload.description,
        course=payload.course,
        priority=payload.priority,
        category=payload.category,
        status=TaskStatus.TODO,
        estimated_minutes=payload.estimated_minutes,
    )
    _apply_deadline(task, deadline)
    db.add(task)
    db.commit()
    return task


@router.get("/{task_id}", response_model=TaskResponse)
def get_task(task_id: str, student: CurrentStudent, db: DbSession) -> Task:
    return _own_task(db, student, task_id)


@router.patch("/{task_id}", response_model=TaskResponse)
def update_task(
    task_id: str, payload: TaskUpdate, zone: RequestZone, student: CurrentStudent, db: DbSession
) -> Task:
    """Only the sent fields change; an explicit null clears description,
    course, due_at and due_date (JSON merge-patch)."""
    task = _own_task(db, student, task_id)
    changes = payload.changes()
    current = Deadline(task.due_at, task.due_date_only, task.due_date)
    try:
        deadline = apply_deadline_patch(current, changes, zone)
    except DeadlineError as error:
        raise _invalid(error) from None
    for field in ("due_at", "due_date_only", "due_date"):
        changes.pop(field, None)
    for field, value in changes.items():
        setattr(task, field, value)
    _apply_deadline(task, deadline)
    db.commit()
    return task


@router.delete("/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(task_id: str, student: CurrentStudent, db: DbSession) -> Response:
    """`404` when the task is already gone; the app treats that as success."""
    db.delete(_own_task(db, student, task_id))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/extract", response_model=TaskExtractResponse)
def extract_tasks(
    payload: TaskExtractRequest,
    zone: RequestZone,
    student: CurrentStudent,
    db: DbSession,
    ai: AI,
    settings: AppSettings,
) -> TaskExtractResponse:
    """Proposed tasks found in a text. Saves no task: each proposal is stored
    for 24 h and becomes a task only through tasks/proposals/confirm."""
    if payload.document_id is not None:
        document = db.scalar(
            select(Document).where(
                Document.id == payload.document_id, Document.student_id == student.id
            )
        )
        if document is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, detail=DOCUMENT_NOT_FOUND)
        if document.status is DocumentStatus.PROCESSING:
            raise HTTPException(status.HTTP_409_CONFLICT, detail=DOCUMENT_PROCESSING)
        if document.status is DocumentStatus.FAILED:
            raise HTTPException(status.HTTP_409_CONFLICT, detail=DOCUMENT_FAILED)
        # Document processing and its AI interface come in Sprint 4.
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=DOCUMENTS_NOT_AVAILABLE)

    assert payload.text is not None  # TaskExtractRequest: exactly one of the two
    # End the read transaction (from the token check) so no database
    # connection is held while the AI works, which can take over a minute.
    db.commit()
    try:
        extraction = ai.extract_tasks(student_id=student.id, text=payload.text, zone=zone)
    except AIServiceError as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(error)) from None

    expires_at = datetime.now(timezone.utc) + timedelta(hours=settings.PROPOSAL_TTL_HOURS)
    proposals = []
    for found in extraction.tasks:
        proposal = new_proposal(student.id, found, expires_at)
        db.add(proposal)
        proposals.append(proposal)
    db.commit()
    return TaskExtractResponse(
        proposed_tasks=[ProposedTaskResponse.model_validate(p) for p in proposals],
        warnings=extraction.warnings,
    )


@router.post(
    "/proposals/confirm", response_model=list[TaskResponse], status_code=status.HTTP_201_CREATED
)
def confirm_proposals(
    payload: ConfirmProposalsRequest, zone: RequestZone, student: CurrentStudent, db: DbSession
) -> list[Task]:
    """Saves the accepted proposals with the student's edits, all or nothing.

    `404` unknown or another student's, `409` already confirmed, `410` expired;
    on any of them no task is saved. The created tasks come back in request order.
    """
    ids = [item.proposal_id for item in payload.tasks]
    # FOR UPDATE: two confirms of the same proposal at once can't both succeed
    # (PostgreSQL; SQLite runs one write at a time anyway).
    rows = db.scalars(
        select(ProposedTask)
        .where(ProposedTask.id.in_(ids), ProposedTask.student_id == student.id)
        .with_for_update()
    ).all()
    proposals = {proposal.id: proposal for proposal in rows}
    now = datetime.now(timezone.utc)

    if len(proposals) != len(ids):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=PROPOSAL_NOT_FOUND)
    if any(proposal.is_confirmed for proposal in rows):
        raise HTTPException(status.HTTP_409_CONFLICT, detail=PROPOSAL_ALREADY_ADDED)
    if any(proposal.expires_at <= now for proposal in rows):
        raise HTTPException(status.HTTP_410_GONE, detail=PROPOSAL_EXPIRED)

    created = []
    for item in payload.tasks:
        proposal = proposals[item.proposal_id]
        try:
            deadline = resolve_deadline(item.due_at, item.due_date_only, item.due_date, zone)
        except DeadlineError as error:
            raise _invalid(error) from None
        # The student's values, not the AI's originals ("the student decides").
        task = Task(
            student_id=student.id,
            title=item.title,
            description=item.description,
            course=item.course,
            priority=item.priority,
            category=item.category or proposal.category,
            status=TaskStatus.TODO,
        )
        _apply_deadline(task, deadline)
        db.add(task)
        db.flush()
        proposal.confirmed_at = now
        proposal.confirmed_task_id = task.id
        created.append(task)
    db.commit()
    return created
