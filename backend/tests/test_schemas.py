"""The wire format. These mirror the Android app's ContractJsonTest."""

import uuid
from datetime import date, datetime, timezone
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.models import TaskCategory, TaskPriority, TaskStatus
from app.schemas import (
    ConfirmProposalsRequest,
    StudentLogin,
    TaskCreate,
    TaskResponse,
    TaskUpdate,
    StudentCreate,
    StudentResponse,
)


def test_enum_values_match_the_contract() -> None:
    assert [s.value for s in TaskStatus] == ["todo", "in_progress", "done"]
    assert [p.value for p in TaskPriority] == ["low", "medium", "high"]
    assert [c.value for c in TaskCategory] == [
        "assignment", "exam", "project", "quiz", "presentation", "other"
    ]


# --- users ------------------------------------------------------------------

def test_register_normalizes_email_and_name_but_not_the_password() -> None:
    user = StudentCreate.model_validate(
        {"email": "  Ada@Uni.EDU ", "password": " pass word ", "full_name": "  Ada Lovelace "}
    )

    assert user.email == "ada@uni.edu"
    assert user.full_name == "Ada Lovelace"
    assert user.password == " pass word "


@pytest.mark.parametrize(
    "body",
    [
        {"email": "not-an-email", "password": "password1", "full_name": "Ada"},
        {"email": "ada@uni.edu", "password": "short", "full_name": "Ada"},
        {"email": "ada@uni.edu", "password": "p" * 129, "full_name": "Ada"},
        {"email": "ada@uni.edu", "password": "password1", "full_name": " A "},
        {"email": "ada@uni.edu", "password": "password1", "full_name": "A" * 101},
        {"email": "ada@uni.edu", "password": "password1"},
    ],
)
def test_register_limits(body: dict[str, str]) -> None:
    with pytest.raises(ValidationError):
        StudentCreate.model_validate(body)


def test_login_lowercases_the_email() -> None:
    assert StudentLogin.model_validate({"email": " Ada@Uni.edu", "password": "x"}).email == "ada@uni.edu"


def test_user_out_has_exactly_the_contract_fields() -> None:
    user = SimpleNamespace(id=uuid.uuid4(), email="ada@uni.edu", full_name="Ada", hashed_password="h")

    body = StudentResponse.model_validate(user).model_dump(mode="json")

    assert set(body) == {"id", "email", "full_name"}


# --- tasks ------------------------------------------------------------------

def test_task_create_defaults() -> None:
    task = TaskCreate.model_validate({"title": "  Essay  "})

    assert task.estimated_minutes is None  # contract v0.5: no default of 60

    assert task.title == "Essay"
    assert task.priority is TaskPriority.MEDIUM
    assert task.category is TaskCategory.OTHER
    assert task.due_at is None and not task.due_date_only and task.due_date is None


def test_task_create_reads_the_apps_date_only_body() -> None:
    task = TaskCreate.model_validate_json(
        '{"title": "Essay", "description": "  ", "course": "", "due_at": "2026-12-01T20:59:00Z",'
        ' "due_date_only": true, "due_date": "2026-12-01", "priority": "high", "category": "exam"}'
    )

    assert task.description is None and task.course is None  # blank means none
    assert task.due_date == date(2026, 12, 1)
    assert task.priority is TaskPriority.HIGH and task.category is TaskCategory.EXAM


@pytest.mark.parametrize(
    "body",
    [
        '{"title": "   "}',
        '{"title": "Essay", "due_at": "2026-12-01T20:59:00"}',  # no offset
        '{"title": "Essay", "due_date_only": true}',
        '{"title": "Essay", "due_date": "2026-12-01"}',
        '{"title": "Essay", "status": "done", "priority": "urgent"}',
        '{"title": "Essay", "category": "Assignment"}',  # the contract is lower-case
        '{"title": "Essay", "due_date_only": true, "due_date": "01.12.2026"}',
        '{"title": "Essay", "due_date_only": true, "due_date": "2026-12-01T00:00:00"}',
        '{"title": "Essay", "due_date_only": true, "due_date": 1764547200}',
        '{"title": "Essay", "due_at": 1764547200}',
    ],
)
def test_task_create_rejects(body: str) -> None:
    with pytest.raises(ValidationError):
        TaskCreate.model_validate_json(body)


def test_task_update_keeps_explicit_nulls_and_drops_missing_fields() -> None:
    update = TaskUpdate.model_validate_json('{"description": null, "due_at": null, "status": "done"}')

    assert update.changes() == {"description": None, "due_at": None, "status": TaskStatus.DONE}


def test_task_update_checks_date_formats_too() -> None:
    with pytest.raises(ValidationError):
        TaskUpdate.model_validate_json('{"due_date": "2026-12-01T00:00:00"}')
    with pytest.raises(ValidationError):
        TaskUpdate.model_validate_json('{"due_at": 1764547200}')
    assert TaskUpdate.model_validate_json('{"due_date": null}').changes() == {"due_date": None}


def test_task_update_blank_text_clears_the_field() -> None:
    assert TaskUpdate.model_validate_json('{"course": "  "}').changes() == {"course": None}


@pytest.mark.parametrize(
    ("field", "label"),
    [("title", "Title"), ("priority", "Priority"), ("status", "Status"), ("category", "Category"),
     ("due_date_only", "Date-only deadline")],
)
def test_task_update_rejects_null_for_fields_that_cant_be_cleared(field: str, label: str) -> None:
    with pytest.raises(ValidationError, match=f"{label} can't be removed"):
        TaskUpdate.model_validate_json(f'{{"{field}": null}}')


def test_task_out_serializes_utc_timestamps_with_z() -> None:
    now = datetime(2026, 11, 20, 14, 0, tzinfo=timezone.utc)
    task = SimpleNamespace(
        id=uuid.UUID("7f3c0000-0000-0000-0000-000000000001"), student_id=uuid.uuid4(), estimated_minutes=90,
        title="Lab report", description=None, course="PHYS 102",
        due_at=now, due_date_only=False, due_date=None,
        priority=TaskPriority.HIGH, status=TaskStatus.IN_PROGRESS, category=TaskCategory.ASSIGNMENT,
        created_at=now, updated_at=now,
    )

    body = TaskResponse.model_validate(task).model_dump(mode="json")

    assert body == {
        "id": "7f3c0000-0000-0000-0000-000000000001",
        "title": "Lab report",
        "description": None,
        "course": "PHYS 102",
        "due_at": "2026-11-20T14:00:00Z",
        "due_date_only": False,
        "due_date": None,
        "priority": "high",
        "status": "in_progress",
        "category": "assignment",
        # Not in the contract yet; the app ignores unknown fields, so adding it is safe.
        "estimated_minutes": 90,
        "created_at": "2026-11-20T14:00:00Z",
        "updated_at": "2026-11-20T14:00:00Z",
    }


# --- proposals ----------------------------------------------------------------

def test_confirm_keeps_the_students_edits_and_an_unknown_category() -> None:
    proposal_id = uuid.uuid4()

    request = ConfirmProposalsRequest.model_validate(
        {"tasks": [{"proposal_id": str(proposal_id), "title": "Edited title", "priority": "high"}]}
    )

    (task,) = request.tasks
    assert task.proposal_id == proposal_id
    assert task.title == "Edited title"
    assert task.category is None  # left out: the backend keeps the proposal's category


@pytest.mark.parametrize(
    "tasks",
    [
        [],
        [{"proposal_id": "11111111-1111-1111-1111-111111111111", "title": "A"}] * 2,
        [{"proposal_id": "not-a-uuid", "title": "A"}],
    ],
)
def test_confirm_rejects(tasks: list[dict[str, str]]) -> None:
    with pytest.raises(ValidationError):
        ConfirmProposalsRequest.model_validate({"tasks": tasks})


def test_login_accepts_any_password_so_a_wrong_one_gets_401_not_422() -> None:
    # The app's sign-in only needs some password; a 200-character one is just wrong.
    assert len(StudentLogin.model_validate({"email": "ada@uni.edu", "password": "p" * 200}).password) == 200


@pytest.mark.parametrize("minutes", [14, 1441])
def test_estimated_minutes_range(minutes: int) -> None:
    with pytest.raises(ValidationError):
        TaskCreate.model_validate({"title": "Essay", "estimated_minutes": minutes})


def test_internal_names_never_reach_the_json() -> None:
    # The app's DTOs know "id", not "student_id"; the database names stay internal.
    assert "student_id" not in TaskResponse.model_fields
    assert set(StudentResponse.model_fields) == {"id", "email", "full_name"}
