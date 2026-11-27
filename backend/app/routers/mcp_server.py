"""MCP server: the backend tools the AI service may call (Sprint 2, Sprint 3).

Agreed on issue #9 (2026-11-25) by Person J, Person Z and Person S:

- The AI may only **read** the student's tasks (`list_tasks`, `get_task`).
  It can't create, change or delete tasks over MCP. New tasks come back as
  proposals in the AI service's answer (`/internal/v1/extract-tasks`, and
  `/internal/v1/chat` later), which the backend stores and the student
  confirms in the app ("the AI proposes, the student decides"). Changes and
  deletes are only suggested in the reply text. So a prompt injection (e.g.
  text in an uploaded document) can't change any data through these tools.
- **Identity never comes from the model.** No tool takes a `student_id`. The
  AI service's code sets it as a request header from the backend's own
  request, and the server reads it from there:

      POST /internal/v1/mcp            (MCP streamable HTTP, stateless, JSON)
      X-Internal-API-Key: <INTERNAL_API_KEY>   required, else 401
      X-Student-ID: <student UUID>             required, else 400

- Sprint 3 (contract v0.5, decision 7): `get_availability`, also read only,
  gives the student's weekly free times in local time for the planning agents.
- Sprint 4 ("Backend decisions (Sprint 4)", 10): `list_documents`, read only,
  lists the student's own documents (metadata only, never file content). The
  AI may only search documents the backend names in its call or this tool lists.
- Tool results use the REST API's `Task` JSON, so the AI sees the same field
  names and lower-case enum values as the app.
- Tool errors (unknown student or task, bad filter) come back as MCP tool
  errors (`isError: true`) with a message the model can act on.
"""

import hmac
import json
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Annotated, Any

from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

from app.config import Settings
from app.documents import is_stale
from app.models import Availability, Document, DocumentStatus, Student, Task, TaskStatus
from app.planner import DEFAULT_DAY
from app.schemas import AvailabilitySlot, TaskResponse, Weekday
from app.schemas.document import DocumentResponse

MCP_PATH = "/mcp"  # mounted under /internal/v1 → /internal/v1/mcp

API_KEY_HEADER = "x-internal-api-key"
STUDENT_HEADER = "x-student-id"

# list_tasks answers with at most this many tasks (the soonest deadlines first).
LIST_LIMIT_MAX = 200

TASK_NOT_FOUND = "No task with this id belongs to the student."
UNKNOWN_STUDENT = "The student in X-Student-ID doesn't exist."

SessionFactory = Callable[[], Session]


# --- Access check -------------------------------------------------------------


class InternalAuth:
    """ASGI wrapper: only the AI service (internal key) gets in, and every
    request names the student it acts for.

    Runs before the MCP transport, so a request without the key never reaches
    a tool. The key is compared in constant time.
    """

    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self.app = app
        self._key = settings.INTERNAL_API_KEY.encode()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        key = headers.get(API_KEY_HEADER, "").encode()
        if not key or not hmac.compare_digest(key, self._key):
            await _reject(send, 401, "Missing or wrong X-Internal-API-Key.")
            return
        if _student_id(headers) is None:
            await _reject(send, 400, "X-Student-ID must be the student's id (a UUID).")
            return
        await self.app(scope, receive, send)


async def _reject(send: Send, status: int, detail: str) -> None:
    body = json.dumps({"detail": detail}).encode()
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())],
        }
    )
    await send({"type": "http.response.body", "body": body})


def _student_id(headers: Any) -> uuid.UUID | None:
    raw = (headers.get(STUDENT_HEADER) or "").strip() if headers is not None else ""
    try:
        return uuid.UUID(raw)
    except ValueError:
        return None


# --- Tools --------------------------------------------------------------------


def _task_json(task: Task) -> dict[str, Any]:
    return TaskResponse.model_validate(task).model_dump(mode="json")


def create_mcp_server(open_session: SessionFactory, settings: Settings) -> MCPServer:
    """The MCP server with the agreed tools. `open_session` gives a new
    database session (tests pass their own)."""
    server = MCPServer(
        "SmartStudent-Backend-MCP",
        # The SDK calls logging.basicConfig with this level; INFO would log every
        # HTTP request of the whole backend.
        log_level="WARNING",
        instructions=(
            "Read-only tools for the student's tasks, weekly free times and uploaded"
            " documents (metadata only). You can't"
            " create, change or delete anything here: suggest new tasks in your answer's"
            " proposals, and describe changes in your reply. Dates are YYYY-MM-DD; task"
            " times are ISO-8601 in UTC; free times are local HH:MM in the student's zone."
        ),
    )

    @contextmanager
    def caller(ctx: Context) -> Iterator[tuple[Session, Student]]:
        """The database session and the student from the request headers
        (checked by InternalAuth), never from tool arguments."""
        headers = ctx.headers
        student_id = _student_id(headers)
        session = open_session()
        try:
            student = session.get(Student, student_id) if student_id is not None else None
            if student is None:
                raise ToolError(UNKNOWN_STUDENT)
            yield session, student
        finally:
            session.close()

    read_only = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)

    @server.tool(annotations=read_only)
    def list_tasks(
        ctx: Context,
        status: Annotated[
            TaskStatus | None, Field(description="Only tasks with this status (todo, in_progress or done).")
        ] = None,
        course: Annotated[str | None, Field(description="Only tasks of this course, e.g. 'PHYS 102'.")] = None,
        limit: Annotated[int, Field(ge=1, le=LIST_LIMIT_MAX, description="At most this many tasks.")] = 100,
    ) -> dict[str, Any]:
        """The student's tasks, soonest deadline first; tasks without a deadline come last.

        A task with due_date_only=true is due at the end of due_date in the
        student's time zone (due_at is 23:59 local, in UTC)."""
        with caller(ctx) as (session, student):
            query = select(Task).where(Task.student_id == student.id)
            if status is not None:
                query = query.where(Task.status == status)
            if course is not None and course.strip():
                query = query.where(Task.course == course.strip())
            total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
            query = query.order_by(Task.due_at.asc().nulls_last(), Task.created_at.asc(), Task.id.asc())
            tasks = session.scalars(query.limit(limit)).all()
            return {"tasks": [_task_json(task) for task in tasks], "total": total}

    @server.tool(annotations=read_only)
    def get_task(
        ctx: Context,
        task_id: Annotated[str, Field(description="The task's id, from list_tasks.")],
    ) -> dict[str, Any]:
        """One of the student's tasks, with its description."""
        with caller(ctx) as (session, student):
            try:
                parsed = uuid.UUID(task_id.strip())
            except ValueError:
                raise ToolError(TASK_NOT_FOUND) from None
            # Another student's task is answered like a missing one.
            task = session.scalar(select(Task).where(Task.id == parsed, Task.student_id == student.id))
            if task is None:
                raise ToolError(TASK_NOT_FOUND)
            return _task_json(task)

    @server.tool(annotations=read_only)
    def get_availability(ctx: Context) -> dict[str, Any]:
        """The student's weekly free times, in which study sessions may be planned.

        Times are local wall-clock "HH:MM" in the student's time zone (X-Timezone),
        Monday first. With no free times set, the planner uses the default day
        (09:00–21:00 every day) and `uses_default` is true."""
        with caller(ctx) as (session, student):
            rows = session.scalars(
                select(Availability)
                .where(Availability.student_id == student.id)
                .order_by(Availability.day_of_week, Availability.start_time)
            ).all()
            slots = [
                AvailabilitySlot(
                    day=Weekday.from_index(row.day_of_week), start_time=row.start_time, end_time=row.end_time
                ).model_dump(mode="json")
                for row in rows
            ]
            start, end = DEFAULT_DAY
            return {
                "slots": slots,
                "uses_default": not slots,
                "default_day": {"start_time": f"{start:%H:%M}", "end_time": f"{end:%H:%M}"},
            }

    @server.tool(annotations=read_only)
    def list_documents(
        ctx: Context,
        status: Annotated[
            DocumentStatus | None,
            Field(description="Only documents with this status (processing, ready or failed)."),
        ] = None,
    ) -> dict[str, Any]:
        """The student's uploaded documents, newest first: id, filename,
        content_type, status, page_count and uploaded_at. Only `ready` documents
        can be searched. No file content is returned."""
        fields = {"id", "filename", "content_type", "status", "page_count", "uploaded_at"}
        with caller(ctx) as (session, student):
            rows = session.scalars(
                select(Document)
                .where(Document.student_id == student.id)
                .order_by(Document.uploaded_at.desc(), Document.id.desc())
            ).all()
            now = datetime.now(timezone.utc)
            documents = []
            for row in rows:
                shown = DocumentResponse.model_validate(row).model_dump(mode="json", include=fields)
                if is_stale(row, now, settings):  # reported as failed, like the REST API
                    shown["status"] = DocumentStatus.FAILED.value
                if status is None or shown["status"] == status.value:
                    documents.append(shown)
            return {"documents": documents, "total": len(documents)}

    return server


def create_mcp_app(server: MCPServer, settings: Settings) -> ASGIApp:
    """The HTTP app to mount at /internal/v1. Run `server.session_manager.run()`
    in the FastAPI lifespan."""
    app = server.streamable_http_app(
        streamable_http_path=MCP_PATH,
        # One JSON response per request and no server-side sessions: every
        # call carries its own headers, so nothing about a student is kept.
        stateless_http=True,
        json_response=True,
        # The SDK's DNS-rebinding check would only allow Host: localhost, which
        # blocks the AI service on another host (e.g. Docker). The internal key
        # already keeps browsers and everyone else out.
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
    return InternalAuth(app, settings)
