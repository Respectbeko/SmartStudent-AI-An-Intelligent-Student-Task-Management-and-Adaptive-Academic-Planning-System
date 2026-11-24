from datetime import datetime, timedelta, timezone
from typing import Optional
from uuid import UUID
from zoneinfo import ZoneInfo
from mcp.server.fastmcp import FastMCP
from app.database import SessionLocal
from app.models import Task, ProposedTask, TaskCategory, TaskPriority, TaskStatus
from app.security import normalize_date_only_deadline

mcp = FastMCP("SmartStudent-Backend-MCP")


@mcp.tool()
def list_tasks(student_id: str, status: Optional[str] = None) -> list[dict]:
    """Retrieve all tasks belonging to the specified student_id."""
    db = SessionLocal()
    try:
        query = db.query(Task).filter(Task.student_id == UUID(student_id))
        if status:
            query = query.filter(Task.status == TaskStatus(status))
        tasks = query.all()
        return [
            {
                "id": str(t.id),
                "title": t.title,
                "course": t.course,
                "category": t.category.value,
                "priority": t.priority.value,
                "status": t.status.value,
                "due_date": t.due_date,
                "due_at": t.due_at.isoformat().replace("+00:00", "Z") if t.due_at else None,
            }
            for t in tasks
        ]
    finally:
        db.close()


@mcp.tool()
def get_task(student_id: str, task_id: str) -> dict:
    """Retrieve full details for a single task scoped to student_id."""
    db = SessionLocal()
    try:
        t = (
            db.query(Task)
            .filter(Task.id == UUID(task_id), Task.student_id == UUID(student_id))
            .first()
        )
        if not t:
            return {"error": "Task not found"}
        return {
            "id": str(t.id),
            "title": t.title,
            "description": t.description,
            "course": t.course,
            "category": t.category.value,
            "priority": t.priority.value,
            "status": t.status.value,
            "due_date": t.due_date,
            "due_date_only": t.due_date_only,
            "due_at": t.due_at.isoformat().replace("+00:00", "Z") if t.due_at else None,
        }
    finally:
        db.close()


@mcp.tool()
def create_proposed_task(
    student_id: str,
    title: str,
    category: str = "Other",
    priority: str = "medium",
    due_date: Optional[str] = None,
    description: Optional[str] = None,
    course: Optional[str] = None,
    timezone_str: str = "UTC",
) -> dict:
    """Create a pending task proposal awaiting student confirmation."""
    db = SessionLocal()
    try:
        tz = ZoneInfo(timezone_str)
        due_date_only = bool(due_date)
        due_at, norm_date = (
            normalize_date_only_deadline(tz, due_date) if due_date else (None, None)
        )
        proposal = ProposedTask(
            student_id=UUID(student_id),
            title=title,
            description=description,
            course=course,
            category=TaskCategory(category),
            priority=TaskPriority(priority),
            due_at=due_at,
            due_date_only=due_date_only,
            due_date=norm_date,
            expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
        )
        db.add(proposal)
        db.commit()
        db.refresh(proposal)
        return {
            "proposal_id": str(proposal.id),
            "title": proposal.title,
            "status": "awaiting_confirmation",
        }
    finally:
        db.close()


@mcp.tool()
def update_task(
    student_id: str,
    task_id: str,
    title: Optional[str] = None,
    status: Optional[str] = None,
    priority: Optional[str] = None,
) -> dict:
    """Update allowed fields on an existing task owned by student_id."""
    db = SessionLocal()
    try:
        t = (
            db.query(Task)
            .filter(Task.id == UUID(task_id), Task.student_id == UUID(student_id))
            .first()
        )
        if not t:
            return {"error": "Task not found"}
        if title is not None:
            t.title = title
        if status is not None:
            t.status = TaskStatus(status)
        if priority is not None:
            t.priority = TaskPriority(priority)
        db.commit()
        return {"id": str(t.id), "title": t.title, "status": t.status.value}
    finally:
        db.close()


@mcp.tool()
def delete_task(student_id: str, task_id: str) -> dict:
    """Delete an existing task owned by student_id."""
    db = SessionLocal()
    try:
        t = (
            db.query(Task)
            .filter(Task.id == UUID(task_id), Task.student_id == UUID(student_id))
            .first()
        )
        if not t:
            return {"error": "Task not found"}
        db.delete(t)
        db.commit()
        return {"deleted": True, "task_id": task_id}
    finally:
        db.close()
