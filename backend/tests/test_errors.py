"""422 bodies: FastAPI's shape, but with messages the app can show to a student."""

from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.schemas import ChatSendRequest, ConfirmProposalsRequest, TaskCreate, TaskUpdate, StudentCreate


@pytest.fixture
def api(settings: Settings) -> TestClient:
    app: FastAPI = create_app(settings)

    @app.post("/test/register")
    def register(body: StudentCreate) -> dict[str, str]:
        return {}

    @app.post("/test/tasks")
    def create_task(body: TaskCreate) -> dict[str, str]:
        return {}

    @app.patch("/test/tasks")
    def update_task(body: TaskUpdate) -> dict[str, str]:
        return {}

    @app.post("/test/confirm")
    def confirm(body: ConfirmProposalsRequest) -> dict[str, str]:
        return {}

    @app.post("/test/chat")
    def chat(body: ChatSendRequest) -> dict[str, str]:
        return {}

    return TestClient(app)


def messages(response: Any) -> list[str]:
    assert response.status_code == 422
    return [item["msg"] for item in response.json()["detail"]]


def test_the_body_keeps_fastapis_shape_without_echoing_the_input(api: TestClient) -> None:
    response = api.post(
        "/test/register", json={"email": "bad", "password": "secret1", "full_name": "A"}
    )

    detail = response.json()["detail"]
    assert all(set(item) == {"loc", "msg", "type"} for item in detail)
    # A rejected password must never come back (the app logs bodies in debug builds).
    assert "secret1" not in response.text
    assert [item["loc"] for item in detail] == [
        ["body", "email"], ["body", "password"], ["body", "full_name"]
    ]


def test_register_messages(api: TestClient) -> None:
    response = api.post(
        "/test/register", json={"email": "bad", "password": "secret1", "full_name": " A "}
    )

    assert messages(response) == [
        "Enter a valid email address.",
        "Password must have at least 8 characters.",
        "Name must have at least 2 characters.",
    ]


def test_missing_fields(api: TestClient) -> None:
    assert messages(api.post("/test/register", json={})) == [
        "Email is required.", "Password is required.", "Name is required."
    ]


def test_task_messages(api: TestClient) -> None:
    assert messages(api.post("/test/tasks", json={"title": "  "})) == ["Title can't be empty."]
    assert messages(api.post("/test/tasks", json={"title": "x" * 201})) == [
        "Title can have at most 200 characters."
    ]
    assert messages(api.post("/test/tasks", json={"title": "x", "priority": "urgent"})) == [
        "Priority must be one of 'low', 'medium' or 'high'."
    ]
    assert messages(api.post("/test/tasks", json={"title": "x", "due_at": "2026-12-01T10:00:00"})) == [
        "Deadline needs a time zone, e.g. 2026-11-20T14:00:00Z."
    ]
    assert messages(api.post("/test/tasks", json={"title": "x", "due_date_only": True})) == [
        "A date-only deadline needs a date."
    ]
    assert messages(
        api.post("/test/tasks", json={"title": "x", "due_date_only": True, "due_date": "1.12.2026"})
    ) == ["Use a date in the form YYYY-MM-DD"]


def test_patch_null_message(api: TestClient) -> None:
    assert messages(api.patch("/test/tasks", json={"status": None})) == ["Status can't be removed."]


def test_list_and_nested_messages(api: TestClient) -> None:
    assert messages(api.post("/test/confirm", json={"tasks": []})) == [
        "Tasks must have at least 1 item."
    ]
    assert messages(
        api.post("/test/confirm", json={"tasks": [{"proposal_id": "nope", "title": "A"}]})
    ) == ["Suggested task isn't a valid id."]


def test_chat_limit_message(api: TestClient) -> None:
    assert messages(api.post("/test/chat", json={"message": "x" * 2001})) == [
        "Message can have at most 2000 characters."
    ]


def test_invalid_json(api: TestClient) -> None:
    response = api.post(
        "/test/tasks", content=b'{"title": ', headers={"Content-Type": "application/json"}
    )

    assert messages(response) == ["The request isn't valid JSON."]
