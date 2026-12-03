"""Authorization and data integrity across the whole API (Sprint 5).

One sweep over every route, so a new endpoint can't skip the checks: the route
table below must list each route the app serves. For each one:

- without a token it is `401` (except the public ones);
- with another student's ids it is `404` (or the agreed `422` for plan
  `task_ids`), and the owner's data is unchanged afterwards;
- lists show only the caller's own data.

Also: nothing the AI proposes becomes a task or a confirmed plan until the
student confirms it, and the MCP tools stay inside the student of the header.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import ChatMessage, Job, ProposedTask, StudyPlan, Task, TaskExtraction
from app.routers.mcp_server import TASK_NOT_FOUND
from tests.conftest import TEST_INTERNAL_KEY, TEST_SECRET, FakeAIService
from tests.test_documents import pdf_bytes
from tests.test_mcp import call, call_error, student_id

API = "/api/v1"
AI_DOCS = "/internal/v1/documents"
AI_EXTRACT = "/internal/v1/extract-tasks"
AI_CHAT = "/internal/v1/chat"
AI_ASK = "/internal/v1/ask"

# Sunday 2026-11-29, 21:00 in Istanbul (the test headers' zone).
NOW = datetime(2026, 11, 29, 18, 0, tzinfo=timezone.utc)
PROPOSAL = {"title": "Data Mining quiz", "due_date_only": True, "due_date": "2026-12-02",
            "priority": "high", "category": "quiz"}


class Clock:
    def __init__(self) -> None:
        self.now = NOW

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        ENVIRONMENT="test",
        DATABASE_URL="sqlite://",
        SECRET_KEY=TEST_SECRET,
        INTERNAL_API_KEY=TEST_INTERNAL_KEY,
        UPLOAD_DIR=tmp_path / "uploads",
        _env_file=None,  # type: ignore[call-arg]
    )


@pytest.fixture(autouse=True)
def fixed_world(api: TestClient, fake_ai: FakeAIService) -> None:
    api.app.state.clock = Clock()  # type: ignore[attr-defined]
    api.app.state.documents.inline = True  # type: ignore[attr-defined]
    fake_ai.routes[("POST", AI_DOCS)] = (200, {"page_count": None, "warnings": []})
    fake_ai.routes[("DELETE", AI_DOCS + "/")] = (204, None)
    fake_ai.routes[("POST", AI_EXTRACT)] = (200, {"proposals": [PROPOSAL], "warnings": []})
    fake_ai.routes[("POST", AI_CHAT)] = (
        200, {"content": "Here is a task.", "proposals": [PROPOSAL], "citations": [], "warnings": []}
    )
    fake_ai.routes[("POST", AI_ASK)] = (
        200, {"status": "insufficient_evidence", "answer": None, "citations": []}
    )
    # plan-advice falls through to the default answer, which isn't advice: the
    # backend then plans alone, as it does when the AI is down.


def ok(response: Any, status: int = 200) -> Any:
    assert response.status_code == status, response.text
    return response.json() if response.content else None


@dataclass
class World:
    """One of everything a student can own, all Ada's."""

    task: str
    proposal: str
    conversation: str
    document: str
    extraction_job: str
    extraction: str
    plan_job: str
    plan: str


@pytest.fixture
def world(api: TestClient, ada: dict[str, str]) -> World:
    task = ok(api.post(f"{API}/tasks", json={"title": "Lab report", "estimated_minutes": 60}, headers=ada), 201)
    ok(api.put(f"{API}/availability", json={"slots": [
        {"day": "monday", "start_time": "10:00", "end_time": "12:00"}]}, headers=ada))
    proposal = ok(api.post(f"{API}/tasks/extract", json={"text": "quiz on Dec 2"}, headers=ada))
    chat = ok(api.post(f"{API}/chat/messages", json={"message": "hi"}, headers=ada))
    document = ok(api.post(f"{API}/documents", files={"file": ("notes.pdf", pdf_bytes(), "application/pdf")},
                           headers=ada), 202)
    assert ok(api.get(f"{API}/documents/{document['id']}", headers=ada))["status"] == "ready"
    extraction_job = ok(api.post(f"{API}/tasks/extract", json={"document_id": document["id"]}, headers=ada), 202)
    extraction = ok(api.get(f"{API}/jobs/{extraction_job['id']}", headers=ada))
    assert extraction["status"] == "succeeded", extraction
    plan_job = ok(api.post(f"{API}/study-plans/generate",
                           json={"start_date": "2026-11-30", "end_date": "2026-12-06"}, headers=ada), 202)
    plan = ok(api.get(f"{API}/jobs/{plan_job['id']}", headers=ada))
    assert plan["status"] == "succeeded", plan
    return World(
        task=task["id"],
        proposal=proposal["proposed_tasks"][0]["id"],
        conversation=chat["conversation_id"],
        document=document["id"],
        extraction_job=extraction_job["id"],
        extraction=extraction["result_id"],
        plan_job=plan_job["id"],
        plan=plan["result_id"],
    )


# --- The route table ------------------------------------------------------------------

PUBLIC = {("GET", "/health"), ("POST", "/auth/register"), ("POST", "/auth/login")}

# Routes that only act on the caller's own new data or list it; the list
# checks are in test_lists_show_only_the_callers_own_data.
OWN_ONLY = {
    ("GET", "/users/me"), ("GET", "/tasks"), ("POST", "/tasks"), ("GET", "/availability"),
    ("PUT", "/availability"), ("GET", "/documents"), ("POST", "/documents"), ("GET", "/study-plans/current"),
}


def _foreign_requests(w: World) -> dict[tuple[str, str], list[tuple[dict[str, Any], int]]]:
    """For each route that takes an id: Bob's requests with Ada's ids and the
    agreed answer. Keys are (method, route path) as the app declares them."""
    return {
        ("GET", "/tasks/{task_id}"): [({"path": f"/tasks/{w.task}"}, 404)],
        ("PATCH", "/tasks/{task_id}"): [({"path": f"/tasks/{w.task}", "json": {"title": "Mine now"}}, 404)],
        ("DELETE", "/tasks/{task_id}"): [({"path": f"/tasks/{w.task}"}, 404)],
        ("POST", "/tasks/extract"): [({"path": "/tasks/extract", "json": {"document_id": w.document}}, 404)],
        ("GET", "/tasks/extract/{extraction_id}"): [({"path": f"/tasks/extract/{w.extraction}"}, 404)],
        ("POST", "/tasks/proposals/confirm"): [
            ({"path": "/tasks/proposals/confirm", "json": {"tasks": [{"proposal_id": w.proposal, "title": "x"}]}},
             404),
        ],
        ("POST", "/chat/messages"): [
            ({"path": "/chat/messages", "json": {"message": "hi", "conversation_id": w.conversation}}, 404),
            ({"path": "/chat/messages", "json": {"message": "hi", "document_ids": [w.document]}}, 404),
        ],
        ("GET", "/chat/conversations/{conversation_id}/messages"): [
            ({"path": f"/chat/conversations/{w.conversation}/messages"}, 404),
        ],
        ("POST", "/study-plans/generate"): [
            ({"path": "/study-plans/generate",
              "json": {"start_date": "2026-11-30", "end_date": "2026-12-06", "task_ids": [w.task]}}, 422),
        ],
        ("GET", "/study-plans/{plan_id}"): [({"path": f"/study-plans/{w.plan}"}, 404)],
        ("POST", "/study-plans/{plan_id}/confirm"): [({"path": f"/study-plans/{w.plan}/confirm"}, 404)],
        ("DELETE", "/study-plans/{plan_id}"): [({"path": f"/study-plans/{w.plan}"}, 404)],
        ("GET", "/jobs/{job_id}"): [
            ({"path": f"/jobs/{w.plan_job}"}, 404), ({"path": f"/jobs/{w.extraction_job}"}, 404),
        ],
        ("GET", "/documents/{document_id}"): [({"path": f"/documents/{w.document}"}, 404)],
        ("DELETE", "/documents/{document_id}"): [({"path": f"/documents/{w.document}"}, 404)],
        ("POST", "/assistant/ask"): [
            ({"path": "/assistant/ask", "json": {"question": "What is due?", "document_ids": [w.document]}}, 404),
        ],
    }


# Ids for the routes' path parameters when only the token is checked.
SOME_ID = "00000000-0000-4000-8000-000000000000"


def app_routes(api: TestClient) -> set[tuple[str, str]]:
    # The OpenAPI schema lists every route, also those of nested routers.
    schema = api.app.openapi()  # type: ignore[attr-defined]
    return {
        (method.upper(), path.removeprefix(API))
        for path, operations in schema["paths"].items()
        for method in operations
    }


def test_the_route_table_lists_every_route_the_app_serves(api: TestClient) -> None:
    w = World(*([SOME_ID] * 8))
    listed = PUBLIC | OWN_ONLY | set(_foreign_requests(w))
    served = app_routes(api)
    assert served - listed == set(), "add the new route to this test's table"
    assert listed - served == set(), "remove the old route from this test's table"


def test_every_route_but_the_public_ones_needs_a_token(api: TestClient) -> None:
    for method, path in sorted(app_routes(api) - PUBLIC):
        url = API + path.format(**{name: SOME_ID for name in _names(path)})
        for headers in ({}, {"Authorization": "Bearer not-a-token"}):
            response = api.request(method, url, headers=headers, json={})
            assert response.status_code == 401, (method, path, response.text)
            assert response.headers.get("WWW-Authenticate") == "Bearer", (method, path)


def _names(path: str) -> list[str]:
    return [part[1:-1] for part in path.split("/") if part.startswith("{")]


# --- Another student's ids ---------------------------------------------------------------


def snapshot(api: TestClient, ada: dict[str, str], w: World) -> dict[str, Any]:
    """Everything of Ada's that a request by Bob could change."""
    return {
        "task": ok(api.get(f"{API}/tasks/{w.task}", headers=ada)),
        "tasks": ok(api.get(f"{API}/tasks", headers=ada)),
        "extraction": ok(api.get(f"{API}/tasks/extract/{w.extraction}", headers=ada)),
        "messages": ok(api.get(f"{API}/chat/conversations/{w.conversation}/messages", headers=ada)),
        "plan": ok(api.get(f"{API}/study-plans/{w.plan}", headers=ada)),
        "jobs": [ok(api.get(f"{API}/jobs/{job}", headers=ada)) for job in (w.plan_job, w.extraction_job)],
        "document": ok(api.get(f"{API}/documents/{w.document}", headers=ada)),
        "documents": ok(api.get(f"{API}/documents", headers=ada)),
        "availability": ok(api.get(f"{API}/availability", headers=ada)),
    }


def test_another_students_ids_are_404_everywhere_and_change_nothing(
    api: TestClient, ada: dict[str, str], bob: dict[str, str], world: World, fake_ai: FakeAIService,
    engine: Engine,
) -> None:
    before = snapshot(api, ada, world)
    calls_before = len(fake_ai.requests)

    for (method, route), requests in _foreign_requests(world).items():
        for request, expected in requests:
            response = api.request(method, API + request["path"], json=request.get("json"), headers=bob)
            assert response.status_code == expected, (method, route, response.text)
            assert "detail" in response.json(), (method, route)

    assert snapshot(api, ada, world) == before
    # None of Bob's requests reached the AI service with Ada's data.
    assert len(fake_ai.requests) == calls_before
    # Bob owns nothing of what he tried.
    bob_id = uuid.UUID(student_id(api, bob))
    with Session(engine) as session:
        for model in (Task, ProposedTask, ChatMessage, StudyPlan):
            assert session.scalar(select(func.count()).select_from(model).where(model.student_id == bob_id)) == 0


def test_the_owner_can_still_use_everything_after_bobs_tries(
    api: TestClient, ada: dict[str, str], bob: dict[str, str], world: World
) -> None:
    for (method, _), requests in _foreign_requests(world).items():
        for request, _expected in requests:
            api.request(method, API + request["path"], json=request.get("json"), headers=bob)

    ok(api.post(f"{API}/study-plans/{world.plan}/confirm", headers=ada))
    ok(api.post(f"{API}/tasks/proposals/confirm",
                json={"tasks": [{"proposal_id": world.proposal, "title": "Data Mining quiz"}]}, headers=ada), 201)
    ok(api.delete(f"{API}/documents/{world.document}", headers=ada), 204)
    ok(api.delete(f"{API}/tasks/{world.task}", headers=ada), 204)


def test_lists_show_only_the_callers_own_data(
    api: TestClient, ada: dict[str, str], bob: dict[str, str], world: World
) -> None:
    ok(api.post(f"{API}/study-plans/{world.plan}/confirm", headers=ada))

    assert ok(api.get(f"{API}/tasks", headers=bob)) == []
    assert ok(api.get(f"{API}/documents", headers=bob)) == []
    assert ok(api.get(f"{API}/availability", headers=bob))["slots"] == []
    assert api.get(f"{API}/study-plans/current", headers=bob).status_code == 404
    me = ok(api.get(f"{API}/users/me", headers=bob))
    assert me["email"] == "bob@uni.edu"
    # Bob's own new data doesn't show up for Ada either.
    ok(api.post(f"{API}/tasks", json={"title": "Bob's essay"}, headers=bob), 201)
    assert [t["title"] for t in ok(api.get(f"{API}/tasks", headers=ada))] == ["Lab report"]


def test_ask_and_chat_without_document_ids_send_only_the_callers_documents(
    api: TestClient, ada: dict[str, str], bob: dict[str, str], world: World, fake_ai: FakeAIService
) -> None:
    ok(api.post(f"{API}/documents", files={"file": ("bob.pdf", pdf_bytes(), "application/pdf")}, headers=bob), 202)
    bob_docs = [d["id"] for d in ok(api.get(f"{API}/documents", headers=bob))]

    ok(api.post(f"{API}/assistant/ask", json={"question": "What is due?"}, headers=bob))
    assert fake_ai.last_body["document_ids"] == bob_docs
    ok(api.post(f"{API}/chat/messages", json={"message": "hi"}, headers=bob))
    assert fake_ai.last_body["document_ids"] == bob_docs
    assert world.document not in bob_docs


# --- The AI proposes, the student decides -------------------------------------------------


def test_nothing_the_ai_proposes_is_saved_until_the_student_confirms(
    api: TestClient, ada: dict[str, str], world: World, engine: Engine
) -> None:
    # The world ran a text extraction, a chat with a proposal, a document
    # extraction and a plan: still only the task Ada added herself.
    assert [t["title"] for t in ok(api.get(f"{API}/tasks", headers=ada))] == ["Lab report"]
    assert api.get(f"{API}/study-plans/current", headers=ada).status_code == 404
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(ProposedTask)) == 3
        assert session.scalar(
            select(func.count()).select_from(ProposedTask).where(ProposedTask.confirmed_at.is_not(None))
        ) == 0

    extracted = ok(api.get(f"{API}/tasks/extract/{world.extraction}", headers=ada))["proposed_tasks"]
    assert extracted[0]["source_document_id"] == world.document
    added = ok(api.post(f"{API}/tasks/proposals/confirm",
                        json={"tasks": [{"proposal_id": extracted[0]["id"], "title": "Quiz (edited)"}]},
                        headers=ada), 201)
    assert [t["title"] for t in added] == ["Quiz (edited)"]
    assert sorted(t["title"] for t in ok(api.get(f"{API}/tasks", headers=ada))) == ["Lab report", "Quiz (edited)"]
    ok(api.post(f"{API}/study-plans/{world.plan}/confirm", headers=ada))
    assert ok(api.get(f"{API}/study-plans/current", headers=ada))["id"] == world.plan


# --- Clean-ups delete only the caller's rows -----------------------------------------------


def owned(engine: Engine, student: str) -> dict[str, int]:
    with Session(engine) as session:
        return {
            model.__name__: session.scalar(
                select(func.count()).select_from(model).where(model.student_id == uuid.UUID(student))
            )
            for model in (StudyPlan, Job, TaskExtraction)
        }


def test_bobs_clean_ups_and_confirms_never_delete_adas_plans_jobs_or_extractions(
    api: TestClient, ada: dict[str, str], bob: dict[str, str], world: World, engine: Engine
) -> None:
    # Ada: a confirmed plan, a second plan left proposed, finished jobs and an
    # extraction result. Then days pass, so all of them are old enough for
    # the clean-ups that run when *Bob* generates or extracts.
    ok(api.post(f"{API}/study-plans/{world.plan}/confirm", headers=ada))
    second = ok(api.post(f"{API}/study-plans/generate",
                         json={"start_date": "2026-11-30", "end_date": "2026-12-06"}, headers=ada), 202)
    assert ok(api.get(f"{API}/jobs/{second['id']}", headers=ada))["status"] == "succeeded"
    ada_id = student_id(api, ada)
    before = owned(engine, ada_id)
    assert before == {"StudyPlan": 2, "Job": 3, "TaskExtraction": 1}
    api.app.state.clock.now = NOW + timedelta(days=5)  # type: ignore[attr-defined]

    ok(api.post(f"{API}/tasks", json={"title": "Bob's essay"}, headers=bob), 201)
    job = ok(api.post(f"{API}/study-plans/generate",
                      json={"start_date": "2026-12-05", "end_date": "2026-12-11"}, headers=bob), 202)
    plan = ok(api.get(f"{API}/jobs/{job['id']}", headers=bob))["result_id"]
    ok(api.post(f"{API}/study-plans/{plan}/confirm", headers=bob))
    document = ok(api.post(f"{API}/documents", files={"file": ("bob.pdf", pdf_bytes(), "application/pdf")},
                           headers=bob), 202)
    ok(api.post(f"{API}/tasks/extract", json={"document_id": document["id"]}, headers=bob), 202)

    assert owned(engine, ada_id) == before


# --- MCP: only the student of the header --------------------------------------------------


def test_mcp_tools_see_only_the_student_of_the_header(
    api: TestClient, ada: dict[str, str], bob: dict[str, str], world: World
) -> None:
    bob_id = student_id(api, bob)

    assert call(api, bob_id, "list_tasks")["total"] == 0
    assert call(api, bob_id, "list_documents")["total"] == 0
    assert call(api, bob_id, "get_availability")["uses_default"] is True
    assert call_error(api, bob_id, "get_task", task_id=world.task) == TASK_NOT_FOUND

    ada_id = student_id(api, ada)
    assert [t["id"] for t in call(api, ada_id, "list_tasks")["tasks"]] == [world.task]
    assert [d["id"] for d in call(api, ada_id, "list_documents")["documents"]] == [world.document]
