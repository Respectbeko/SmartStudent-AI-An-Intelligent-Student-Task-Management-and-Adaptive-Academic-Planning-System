"""Error responses the Android app can show to the student.

FastAPI's 422 body is kept in its standard shape, `{"detail": [{"loc", "msg",
"type"}]}`, because the app joins the `msg` values and shows them. This module
makes each `msg` readable for a student (contract, Conventions → Errors), and
leaves out `input` and `ctx`, which would echo the request back, including a
rejected password.
"""

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

# Field names as the student knows them from the app's screens.
FIELD_LABELS = {
    "email": "Email",
    "password": "Password",
    "full_name": "Name",
    "title": "Title",
    "description": "Description",
    "course": "Course",
    "due_at": "Deadline",
    "due_date": "Due date",
    "due_date_only": "Date-only deadline",
    "priority": "Priority",
    "status": "Status",
    "category": "Category",
    "tasks": "Tasks",
    "proposal_id": "Suggested task",
    "message": "Message",
    "conversation_id": "Conversation",
    "client_message_id": "Message id",
    "document_ids": "Documents",
    "document_id": "Document",
    "question": "Question",
    "file": "File",
    "text": "Text",
    "estimated_minutes": "Estimated time",
    "start_date": "Start date",
    "end_date": "End date",
    "daily_study_minutes": "Daily study time",
    "task_ids": "Tasks",
    "slots": "Free times",
    "day": "Day",
    "start_time": "Start time",
    "end_time": "End time",
}

# Fields that hold lists; their length errors count items, not characters.
_LIST_FIELDS = {"tasks", "document_ids", "task_ids", "slots"}

_VALUE_ERROR_PREFIX = "Value error, "


def _field(loc: tuple[Any, ...]) -> str | None:
    """The innermost named field, e.g. ("body", "tasks", 0, "title") → "title"."""
    for part in reversed(loc):
        if isinstance(part, str) and part != "body":
            return part
    return None


def _label(field: str | None) -> str:
    if field is None:
        return "This value"
    return FIELD_LABELS.get(field, field.replace("_", " ").capitalize())


def _plural(count: int, word: str) -> str:
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


def student_message(error: dict[str, Any]) -> str:
    kind = error.get("type", "")
    ctx = error.get("ctx") or {}
    field = _field(tuple(error.get("loc", ())))
    label = _label(field)
    unit = "item" if field in _LIST_FIELDS else "character"

    if kind == "missing":
        return f"{label} is required."
    if kind in ("string_too_short", "too_short"):
        minimum = ctx.get("min_length", 1)
        if minimum == 1 and unit == "character":
            return f"{label} can't be empty."
        return f"{label} must have at least {_plural(minimum, unit)}."
    if kind in ("string_too_long", "too_long"):
        return f"{label} can have at most {_plural(ctx.get('max_length', 0), unit)}."
    if kind in ("greater_than_equal", "less_than_equal"):
        suffix = " minutes" if field is not None and field.endswith("_minutes") else ""
        if kind == "greater_than_equal":
            return f"{label} must be at least {ctx.get('ge')}{suffix}."
        return f"{label} can be at most {ctx.get('le')}{suffix}."
    if kind == "enum":
        return f"{label} must be one of {ctx.get('expected', 'the allowed values')}."
    if kind == "timezone_aware":
        return f"{label} needs a time zone, e.g. 2026-11-20T14:00:00Z."
    if kind.startswith(("datetime_", "date_")):
        return f"{label} isn't a valid date."
    if kind == "uuid_parsing" or kind == "uuid_type":
        return f"{label} isn't a valid id."
    if kind == "json_invalid":
        return "The request isn't valid JSON."
    if kind == "value_error":
        if field == "email":
            return "Enter a valid email address."
        message = str(error.get("msg", ""))
        if message.startswith(_VALUE_ERROR_PREFIX):
            message = message[len(_VALUE_ERROR_PREFIX):]
        return message or f"{label} isn't valid."
    if kind.endswith("_type") or kind.endswith("_parsing"):
        return f"{label} has the wrong type."
    return f"{label} isn't valid."


def _clean(error: dict[str, Any]) -> dict[str, Any]:
    return {
        "loc": list(error.get("loc", ())),
        "msg": student_message(error),
        "type": error.get("type", "value_error"),
    }


async def _validation_error(_request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    return JSONResponse(status_code=422, content={"detail": [_clean(e) for e in exc.errors()]})


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(RequestValidationError, _validation_error)
