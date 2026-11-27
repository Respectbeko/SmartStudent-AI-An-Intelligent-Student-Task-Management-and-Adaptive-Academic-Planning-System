"""tasks/extract (through the AI service) and tasks/proposals/confirm
(contract "AI-proposed tasks", v0.4; AI interface agreed on issue #9)."""

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from app.ai_client import AI_UNAVAILABLE
from app.models import Document, DocumentStatus, ProposedTask, Student, Task
from tests.conftest import AI_TEST_URL, FIXED_NOW, TEST_INTERNAL_KEY, FakeAIService

EXTRACT = "/api/v1/tasks/extract"
CONFIRM = "/api/v1/tasks/proposals/confirm"
TASKS = "/api/v1/tasks"

PROPOSAL_FIELDS = {
    "id", "title", "description", "course", "due_at", "due_date_only", "due_date",
    "priority", "category", "source_document_id", "evidence", "expires_at",
}

# What Person Z's service returns for the MVP: title, a date-only deadline,
# priority and category (capitalized, as the model writes it).
QUIZ = {"title": "Data Mining quiz", "due_date_only": True, "due_date": "2026-12-02",
        "priority": "high", "category": "Quiz"}
ESSAY = {"title": "History essay", "due_date_only": False, "due_date": None,
         "priority": "medium", "category": "Assignment"}


def extract(api: TestClient, headers: dict[str, str], text: str = "quiz on Dec 2, essay sometime") -> Any:
    response = api.post(EXTRACT, json={"text": text}, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


# --- tasks/extract -------------------------------------------------------------


def test_extract_calls_the_ai_service_as_agreed(
    api: TestClient, ada: dict[str, str], fake_ai: FakeAIService
) -> None:
    extract(api, ada, "  Lab report due next Friday  ")
    request = fake_ai.requests[-1]
    assert str(request.url) == f"{AI_TEST_URL}/internal/v1/extract-tasks"
    assert request.method == "POST"
    assert request.headers["X-Internal-API-Key"] == TEST_INTERNAL_KEY
    student_id = api.get("/api/v1/users/me", headers=ada).json()["id"]
    assert fake_ai.last_body == {
        "student_id": student_id,
        "message": "Lab report due next Friday",
        "timezone": "Europe/Istanbul",
        "current_time_utc": FIXED_NOW.isoformat().replace("+00:00", "Z"),
    }


def test_extract_returns_stored_proposals_in_the_contract_shape(
    api: TestClient, ada: dict[str, str], fake_ai: FakeAIService, engine: Engine
) -> None:
    fake_ai.answer = {"proposals": [QUIZ, ESSAY], "warnings": ["No deadline found for 1 task"]}
    body = extract(api, ada)
    assert set(body) == {"proposed_tasks", "warnings"}
    assert body["warnings"] == ["No deadline found for 1 task"]
    quiz, essay = body["proposed_tasks"]
    assert set(quiz) == PROPOSAL_FIELDS
    assert quiz["title"] == "Data Mining quiz"
    assert quiz["due_date"] == "2026-12-02" and quiz["due_date_only"] is True
    assert quiz["due_at"] == "2026-12-02T20:59:00Z"  # 23:59 in Istanbul
    assert quiz["priority"] == "high"
    assert quiz["category"] == "quiz"  # lower-cased for the API
    assert essay["due_at"] is None and essay["category"] == "assignment"
    assert quiz["source_document_id"] is None and quiz["evidence"] is None
    expires = datetime.fromisoformat(quiz["expires_at"])
    assert timedelta(hours=23, minutes=59) < expires - datetime.now(timezone.utc) <= timedelta(hours=24)
    # Stored as proposals, not as tasks.
    with Session(engine) as session:
        assert session.scalar(select(Task.id)) is None
        assert {str(p.id) for p in session.scalars(select(ProposedTask))} == {quiz["id"], essay["id"]}
    assert api.get(TASKS, headers=ada).json() == []


def test_extract_with_no_tasks_found(api: TestClient, ada: dict[str, str], fake_ai: FakeAIService) -> None:
    fake_ai.answer = {"proposals": []}
    assert extract(api, ada) == {"proposed_tasks": [], "warnings": []}


@pytest.mark.parametrize(
    ("ai_fields", "expected"),
    [
        # A timed deadline with an offset is kept as that instant.
        ({"due_at": "2026-12-04T17:00:00+03:00"}, ("2026-12-04T14:00:00Z", False, None)),
        # A date-only flag with only due_at: that instant's day in the student's zone.
        ({"due_date_only": True, "due_at": "2026-12-04T22:30:00Z"}, ("2026-12-05T20:59:00Z", True, "2026-12-05")),
        # due_date wins and makes the deadline date only.
        ({"due_date": "2026-12-04", "due_at": "2026-12-01T10:00:00Z"}, ("2026-12-04T20:59:00Z", True, "2026-12-04")),
        # Nothing usable: no deadline, never invented.
        ({"due_date_only": True}, (None, False, None)),
        ({}, (None, False, None)),
    ],
)
def test_ai_deadlines_are_normalized(
    api: TestClient, ada: dict[str, str], fake_ai: FakeAIService,
    ai_fields: dict[str, Any], expected: tuple[Any, ...],
) -> None:
    fake_ai.answer = {"proposals": [{"title": "Task", **ai_fields}]}
    proposal = extract(api, ada)["proposed_tasks"][0]
    assert (proposal["due_at"], proposal["due_date_only"], proposal["due_date"]) == expected


@pytest.mark.parametrize(
    "ai_fields",
    [
        {"due_date": "next Friday"},
        {"due_date": "2026-02-30"},
        {"due_at": "2026-12-04T17:00:00"},  # no offset: never guessed
        {"due_at": "tomorrow"},
    ],
)
def test_an_unreadable_ai_deadline_becomes_none_with_a_warning(
    api: TestClient, ada: dict[str, str], fake_ai: FakeAIService, ai_fields: dict[str, Any]
) -> None:
    fake_ai.answer = {"proposals": [{"title": "Lab report", **ai_fields}]}
    body = extract(api, ada)
    assert body["proposed_tasks"][0]["due_at"] is None
    assert body["warnings"] == ["The deadline of “Lab report” couldn't be read, so it has none. Please add it."]


def test_ai_values_are_cleaned_up(api: TestClient, ada: dict[str, str], fake_ai: FakeAIService) -> None:
    fake_ai.answer = {
        "proposals": [
            {
                "title": "  Lab\nreport  " + "x" * 300,
                "course": "  PHYS   102 ",
                "description": "   ",
                "priority": "URGENT",
                "category": "Homework",
                "evidence": "  due Friday  ",
                "source_document_id": str(uuid.uuid4()),  # not from a document: ignored
                "unknown_field": 1,
            }
        ],
        "warnings": ["  one  ", 42, "", None],
    }
    body = extract(api, ada)
    proposal = body["proposed_tasks"][0]
    assert proposal["title"].startswith("Lab report x") and len(proposal["title"]) == 200
    assert proposal["course"] == "PHYS 102"
    assert proposal["description"] is None
    assert proposal["priority"] == "medium" and proposal["category"] == "other"
    assert proposal["evidence"] == "due Friday"
    assert proposal["source_document_id"] is None
    assert body["warnings"] == ["one"]


def test_unreadable_proposals_are_left_out_with_a_warning(
    api: TestClient, ada: dict[str, str], fake_ai: FakeAIService
) -> None:
    fake_ai.answer = {"proposals": [QUIZ, {"title": "  "}, {"due_date": "2026-12-01"}, "text", {"title": 5}]}
    body = extract(api, ada)
    assert [p["title"] for p in body["proposed_tasks"]] == ["Data Mining quiz"]
    assert body["warnings"] == ["4 suggestions from the assistant couldn't be read and were left out."]

    fake_ai.answer = {"proposals": [QUIZ, {"title": ""}]}
    assert extract(api, ada)["warnings"] == ["1 suggestion from the assistant couldn't be read and was left out."]


def test_at_most_50_proposals_per_answer(api: TestClient, ada: dict[str, str], fake_ai: FakeAIService) -> None:
    fake_ai.answer = {"proposals": [{"title": f"Task {i}"} for i in range(60)]}
    body = extract(api, ada)
    assert len(body["proposed_tasks"]) == 50
    assert body["warnings"] == ["Only the first 50 suggested tasks are shown."]


@pytest.mark.parametrize(
    "fail",
    [
        lambda ai: setattr(ai, "error", httpx2.ConnectError("refused")),
        lambda ai: setattr(ai, "error", httpx2.ReadTimeout("slow")),
        lambda ai: setattr(ai, "status", 500),
        lambda ai: setattr(ai, "status", 401),  # wrong internal key
        lambda ai: setattr(ai, "status", 422),
        lambda ai: setattr(ai, "raw", b"<html>oops</html>"),
        lambda ai: setattr(ai, "answer", ["not", "an", "object"]),
        lambda ai: setattr(ai, "answer", {"proposals": "none"}),
        lambda ai: setattr(ai, "answer", {"proposals": [], "warnings": "x"}),
    ],
)
def test_any_ai_failure_is_a_readable_503_and_saves_nothing(
    api: TestClient, ada: dict[str, str], fake_ai: FakeAIService, engine: Engine, fail: Any
) -> None:
    fake_ai.answer = {"proposals": [QUIZ]}
    fail(fake_ai)
    response = api.post(EXTRACT, json={"text": "quiz"}, headers=ada)
    assert response.status_code == 503
    assert response.json() == {"detail": AI_UNAVAILABLE}
    with Session(engine) as session:
        assert session.scalar(select(ProposedTask.id)) is None


@pytest.mark.parametrize(
    "body",
    [{}, {"text": "   "}, {"text": "a", "document_id": str(uuid.uuid4())}, {"text": "x" * 20_001}],
)
def test_extract_needs_exactly_one_source(
    api: TestClient, ada: dict[str, str], fake_ai: FakeAIService, body: dict[str, Any]
) -> None:
    assert api.post(EXTRACT, json=body, headers=ada).status_code == 422
    assert fake_ai.requests == []


def _add_document(engine: Engine, email: str, status: DocumentStatus) -> str:
    with Session(engine) as session:
        student = session.scalar(select(Student).where(Student.email == email))
        assert student is not None
        document = Document(
            student_id=student.id, filename="syllabus.pdf", content_type="application/pdf",
            file_path="x", file_size_bytes=1, status=status,
        )
        session.add(document)
        session.commit()
        return str(document.id)


def test_extract_from_a_document(
    api: TestClient, ada: dict[str, str], bob: dict[str, str], engine: Engine, fake_ai: FakeAIService
) -> None:
    def status_of(headers: dict[str, str], document_id: str) -> int:
        return api.post(EXTRACT, json={"document_id": document_id}, headers=headers).status_code

    assert status_of(ada, str(uuid.uuid4())) == 404
    assert status_of(ada, _add_document(engine, "ada@uni.edu", DocumentStatus.PROCESSING)) == 409
    assert status_of(ada, _add_document(engine, "ada@uni.edu", DocumentStatus.FAILED)) == 409
    ready = _add_document(engine, "ada@uni.edu", DocumentStatus.READY)
    assert status_of(bob, ready) == 404  # another student's
    assert fake_ai.requests == []
    # A ready document starts a task_extraction job (Sprint 4, tests/test_documents.py).
    assert status_of(ada, ready) == 202


# --- tasks/proposals/confirm -------------------------------------------------------


def edited(proposal: dict[str, Any], **changes: Any) -> dict[str, Any]:
    """The confirm item the app builds from a proposal, with the student's edits."""
    item = {
        "proposal_id": proposal["id"],
        "title": proposal["title"],
        "description": proposal["description"],
        "course": proposal["course"],
        "due_at": proposal["due_at"],
        "due_date_only": proposal["due_date_only"],
        "due_date": proposal["due_date"],
        "priority": proposal["priority"],
        "category": proposal["category"],
    }
    return item | changes


@pytest.fixture
def proposals(api: TestClient, ada: dict[str, str], fake_ai: FakeAIService) -> list[dict[str, Any]]:
    fake_ai.answer = {"proposals": [QUIZ, ESSAY]}
    return extract(api, ada)["proposed_tasks"]


def test_confirm_saves_the_students_edits_in_request_order(
    api: TestClient, ada: dict[str, str], proposals: list[dict[str, Any]]
) -> None:
    quiz, essay = proposals
    body = {
        "tasks": [
            edited(essay, title="History essay (final)", course="HIST 110",
                   due_at="2026-12-10T09:00:00Z", priority="low"),
            edited(quiz, due_date="2026-12-03", due_at=None),
        ]
    }
    response = api.post(CONFIRM, json=body, headers=ada)
    assert response.status_code == 201
    essay_task, quiz_task = response.json()
    assert essay_task["title"] == "History essay (final)" and essay_task["course"] == "HIST 110"
    assert essay_task["due_at"] == "2026-12-10T09:00:00Z" and essay_task["priority"] == "low"
    assert essay_task["category"] == "assignment" and essay_task["status"] == "todo"
    assert quiz_task["due_date"] == "2026-12-03" and quiz_task["due_at"] == "2026-12-03T20:59:00Z"
    assert {t["id"] for t in api.get(TASKS, headers=ada).json()} == {essay_task["id"], quiz_task["id"]}


def test_confirm_without_category_keeps_the_proposals(
    api: TestClient, ada: dict[str, str], proposals: list[dict[str, Any]]
) -> None:
    item = edited(proposals[0])
    del item["category"]
    task = api.post(CONFIRM, json={"tasks": [item]}, headers=ada).json()[0]
    assert task["category"] == "quiz"


def test_confirm_a_proposal_without_a_deadline(
    api: TestClient, ada: dict[str, str], proposals: list[dict[str, Any]]
) -> None:
    task = api.post(CONFIRM, json={"tasks": [edited(proposals[1])]}, headers=ada).json()[0]
    assert task["due_at"] is None and task["due_date_only"] is False


def test_confirm_marks_the_proposal_as_used(
    api: TestClient, ada: dict[str, str], proposals: list[dict[str, Any]], engine: Engine
) -> None:
    task = api.post(CONFIRM, json={"tasks": [edited(proposals[0])]}, headers=ada).json()[0]
    with Session(engine) as session:
        proposal = session.get(ProposedTask, uuid.UUID(proposals[0]["id"]))
        assert proposal is not None and proposal.is_confirmed
        assert str(proposal.confirmed_task_id) == task["id"]


def _task_count(engine: Engine) -> int:
    with Session(engine) as session:
        return len(session.scalars(select(Task.id)).all())


def test_confirming_twice_is_409_and_saves_nothing_more(
    api: TestClient, ada: dict[str, str], proposals: list[dict[str, Any]], engine: Engine
) -> None:
    quiz, essay = proposals
    assert api.post(CONFIRM, json={"tasks": [edited(quiz)]}, headers=ada).status_code == 201
    response = api.post(CONFIRM, json={"tasks": [edited(essay), edited(quiz)]}, headers=ada)
    assert response.status_code == 409
    assert response.json() == {"detail": "A suggested task was already added to your tasks."}
    assert _task_count(engine) == 1


def test_an_expired_proposal_is_410_and_saves_nothing(
    api: TestClient, ada: dict[str, str], proposals: list[dict[str, Any]], engine: Engine
) -> None:
    quiz, essay = proposals
    with Session(engine) as session:
        session.execute(
            update(ProposedTask)
            .where(ProposedTask.id == uuid.UUID(essay["id"]))
            .values(expires_at=datetime.now(timezone.utc) - timedelta(seconds=1))
        )
        session.commit()
    response = api.post(CONFIRM, json={"tasks": [edited(quiz), edited(essay)]}, headers=ada)
    assert response.status_code == 410
    assert "expired" in response.json()["detail"]
    assert _task_count(engine) == 0


def test_unknown_or_another_students_proposal_is_404_and_saves_nothing(
    api: TestClient, ada: dict[str, str], bob: dict[str, str],
    proposals: list[dict[str, Any]], engine: Engine,
) -> None:
    quiz, _ = proposals
    unknown = edited(quiz, proposal_id=str(uuid.uuid4()))
    assert api.post(CONFIRM, json={"tasks": [edited(quiz), unknown]}, headers=ada).status_code == 404
    assert api.post(CONFIRM, json={"tasks": [edited(quiz)]}, headers=bob).status_code == 404
    assert _task_count(engine) == 0
    # Still confirmable by its owner afterwards.
    assert api.post(CONFIRM, json={"tasks": [edited(quiz)]}, headers=ada).status_code == 201


def test_a_404_wins_over_a_409(
    api: TestClient, ada: dict[str, str], proposals: list[dict[str, Any]]
) -> None:
    quiz, _ = proposals
    api.post(CONFIRM, json={"tasks": [edited(quiz)]}, headers=ada)
    unknown = edited(quiz, proposal_id=str(uuid.uuid4()))
    assert api.post(CONFIRM, json={"tasks": [edited(quiz), unknown]}, headers=ada).status_code == 404


@pytest.mark.parametrize(
    "change",
    [
        {"title": ""},
        {"due_date_only": False},  # due_date "2026-12-02" without date only
        {"due_at": "2026-12-02T10:00:00"},
        {"category": "Quiz"},
        {"proposal_id": "pt1"},
    ],
)
def test_invalid_edits_are_422_and_save_nothing(
    api: TestClient, ada: dict[str, str], proposals: list[dict[str, Any]],
    engine: Engine, change: dict[str, Any],
) -> None:
    response = api.post(
        CONFIRM, json={"tasks": [edited(proposals[1]), edited(proposals[0], **change)]}, headers=ada
    )
    assert response.status_code == 422
    assert _task_count(engine) == 0


def test_the_old_proposal_ids_body_is_422(
    api: TestClient, ada: dict[str, str], proposals: list[dict[str, Any]]
) -> None:
    response = api.post(CONFIRM, json={"proposal_ids": [proposals[0]["id"]]}, headers=ada)
    assert response.status_code == 422


def test_the_same_proposal_twice_in_one_request_is_422(
    api: TestClient, ada: dict[str, str], proposals: list[dict[str, Any]]
) -> None:
    item = edited(proposals[0])
    assert api.post(CONFIRM, json={"tasks": [item, item]}, headers=ada).status_code == 422
    assert api.post(CONFIRM, json={"tasks": []}, headers=ada).status_code == 422


def test_ai_dates_out_of_range_become_no_deadline(
    api: TestClient, ada: dict[str, str], fake_ai: FakeAIService
) -> None:
    fake_ai.answer = {
        "proposals": [
            {"title": "a", "due_date": "9999-12-31"},
            {"title": "b", "due_at": "0001-01-01T00:00:00+05:00"},
            {"title": "c", "due_date_only": True, "due_at": "9999-12-31T23:00:00+00:00"},
        ]
    }
    response = api.post(EXTRACT, json={"text": "x"}, headers={**ada, "X-Timezone": "Pacific/Honolulu"})
    assert response.status_code == 200
    body = response.json()
    assert [p["due_at"] for p in body["proposed_tasks"]] == [None, None, None]
    assert len(body["warnings"]) == 3


def test_null_proposals_mean_none_found(api: TestClient, ada: dict[str, str], fake_ai: FakeAIService) -> None:
    fake_ai.answer = {"proposals": None, "warnings": None}
    assert extract(api, ada) == {"proposed_tasks": [], "warnings": []}


def test_no_database_connection_is_held_while_the_ai_works(
    api: TestClient, ada: dict[str, str], fake_ai: FakeAIService, engine: Engine
) -> None:
    from sqlalchemy import event

    checked_out = 0

    def on_checkout(*_args: Any) -> None:
        nonlocal checked_out
        checked_out += 1

    def on_checkin(*_args: Any) -> None:
        nonlocal checked_out
        checked_out -= 1

    seen: list[int] = []
    event.listen(engine, "checkout", on_checkout)
    event.listen(engine, "checkin", on_checkin)
    fake_ai.on_request = lambda: seen.append(checked_out)
    try:
        fake_ai.answer = {"proposals": [QUIZ]}
        extract(api, ada)
    finally:
        event.remove(engine, "checkout", on_checkout)
        event.remove(engine, "checkin", on_checkin)
    assert seen == [0]
