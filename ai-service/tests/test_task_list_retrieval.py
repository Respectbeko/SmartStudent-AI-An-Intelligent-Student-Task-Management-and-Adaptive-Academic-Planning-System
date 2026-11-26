import asyncio

import pytest
from fastapi.testclient import TestClient

from app import config, main
from app.agents import chat_orchestrator
from app.agents.chat_orchestrator import (
    format_task_list,
    retrieve_tasks_if_needed,
)
from app.errors import MCP_UNAVAILABLE, MCPUnavailableError


STUDENT_ID = "3f8c2a4e-9b1d-4c7e-8a2f-6d5b4c3a2e1f"
INTERNAL_KEY = "test-internal-key-not-a-real-secret"
TIMEZONE = "Europe/Istanbul"

HEADERS = {
    "X-Internal-API-Key": INTERNAL_KEY,
    "X-Student-ID": STUDENT_ID,
    "X-Timezone": TIMEZONE,
}

CHAT_BODY = {
    "student_id": STUDENT_ID,
    "conversation_id": "0b1c2d3e-4f5a-6b7c-8d9e-0f1a2b3c4d5e",
    "message": "What tasks do I have?",
    "history": [],
    "document_ids": None,
    "timezone": TIMEZONE,
    "current_time_utc": "2026-11-25T09:00:00Z",
}


def test_mocked_non_empty_task_list_is_parsed_and_formatted(monkeypatch):
    task_list = {
        "tasks": [
            {
                "title": "Database Project",
                "category": "Project",
                "status": "todo",
                "priority": "high",
                "due_date_only": True,
                "due_date": "2026-12-04",
                "due_at": None,
            },
            {
                "title": "Networking Exam",
                "category": "Exam",
                "status": "in_progress",
                "priority": "medium",
                "due_date_only": False,
                "due_date": None,
                "due_at": "2026-12-10T12:00:00Z",
            },
        ],
        "total": 2,
    }

    async def fake_list_student_tasks(**kwargs):
        return task_list

    monkeypatch.setattr(
        chat_orchestrator,
        "list_student_tasks",
        fake_list_student_tasks,
    )

    retrieved = asyncio.run(
        retrieve_tasks_if_needed(
            "What tasks do I have?",
            STUDENT_ID,
            TIMEZONE,
        )
    )
    formatted = format_task_list(retrieved)

    assert retrieved == task_list
    assert "You have 2 task(s):" in formatted
    assert "Database Project" in formatted
    assert "Dec 04, 2026" in formatted
    assert "Networking Exam" in formatted
    assert "Dec 10, 2026 12:00 UTC" in formatted


def test_mocked_empty_task_list_is_formatted_as_empty():
    formatted = format_task_list({"tasks": [], "total": 0})

    assert formatted == "You currently have no tasks."


@pytest.mark.parametrize(
    "malformed",
    [
        {},
        {"tasks": "not a list", "total": 1},
        {"tasks": []},
        {"tasks": [], "total": "0"},
        {"tasks": [{}], "total": 1},
        [],
    ],
)
def test_malformed_task_list_is_an_error_not_an_empty_list(malformed):
    with pytest.raises(MCPUnavailableError):
        format_task_list(malformed)


def test_malformed_deadline_is_an_error_not_no_deadline():
    with pytest.raises(MCPUnavailableError):
        format_task_list(
            {
                "tasks": [
                    {
                        "title": "Database Project",
                        "due_date_only": True,
                        "due_date": "not-a-date",
                    }
                ],
                "total": 1,
            }
        )


def test_retrieval_propagates_mcp_failure(monkeypatch):
    async def fake_list_student_tasks(**kwargs):
        raise MCPUnavailableError()

    monkeypatch.setattr(
        chat_orchestrator,
        "list_student_tasks",
        fake_list_student_tasks,
    )

    with pytest.raises(MCPUnavailableError):
        asyncio.run(
            retrieve_tasks_if_needed(
                "What tasks do I have?",
                STUDENT_ID,
                TIMEZONE,
            )
        )


def test_chat_endpoint_returns_safe_503_when_mcp_fails(monkeypatch):
    monkeypatch.setattr(config, "INTERNAL_API_KEY", INTERNAL_KEY)

    async def fake_retrieve(**kwargs):
        raise MCPUnavailableError()

    monkeypatch.setattr(main, "retrieve_tasks_if_needed", fake_retrieve)

    client = TestClient(main.app)
    response = client.post(
        "/internal/v1/chat",
        json=CHAT_BODY,
        headers=HEADERS,
    )

    assert response.status_code == 503
    assert response.json() == {"detail": MCP_UNAVAILABLE}
    assert INTERNAL_KEY not in response.text
    assert STUDENT_ID not in response.text


def _task(title, status="todo", due_at=None):
    return {
        "title": title,
        "category": "exam",
        "status": status,
        "priority": "medium",
        "due_date_only": False,
        "due_date": None,
        "due_at": due_at,
    }


def test_timed_deadline_is_shown_in_the_students_time_zone():
    formatted = format_task_list(
        {"tasks": [_task("OS Exam", due_at="2026-12-03T06:00:00Z")], "total": 1},
        timezone="Europe/Istanbul",
    )

    assert "Due Dec 03, 2026 09:00" in formatted
    assert "UTC" not in formatted


def test_chat_reply_uses_the_request_time_zone(monkeypatch):
    async def fake_list_student_tasks(**kwargs):
        return {
            "tasks": [_task("OS Exam", due_at="2026-12-03T06:00:00Z")],
            "total": 1,
        }

    monkeypatch.setattr(config, "INTERNAL_API_KEY", INTERNAL_KEY)
    monkeypatch.setattr(
        chat_orchestrator, "list_student_tasks", fake_list_student_tasks
    )

    response = TestClient(main.app).post(
        "/internal/v1/chat", headers=HEADERS, json=CHAT_BODY
    )

    assert response.status_code == 200
    assert "Dec 03, 2026 09:00" in response.json()["content"]


def _retrieve(monkeypatch, message, task_list):
    async def fake_list_student_tasks(**kwargs):
        return task_list

    monkeypatch.setattr(
        chat_orchestrator, "list_student_tasks", fake_list_student_tasks
    )
    return asyncio.run(retrieve_tasks_if_needed(message, STUDENT_ID, TIMEZONE))


def test_unfinished_tasks_leave_out_done_ones(monkeypatch):
    retrieved = _retrieve(
        monkeypatch,
        "Show my unfinished tasks",
        {
            "tasks": [_task("Essay", "done"), _task("Quiz"), _task("Lab", "in_progress")],
            "total": 3,
        },
    )
    formatted = format_task_list(retrieved, timezone=TIMEZONE)

    assert "You have 2 unfinished task(s):" in formatted
    assert "Essay" not in formatted
    assert "Quiz" in formatted and "Lab" in formatted


def test_no_unfinished_tasks(monkeypatch):
    retrieved = _retrieve(
        monkeypatch,
        "any pending tasks?",
        {"tasks": [_task("Essay", "done")], "total": 1},
    )

    assert format_task_list(retrieved) == "You have no unfinished tasks."


def test_all_tasks_keep_done_ones(monkeypatch):
    retrieved = _retrieve(
        monkeypatch,
        "What tasks do I have?",
        {"tasks": [_task("Essay", "done"), _task("Quiz")], "total": 2},
    )

    assert "You have 2 task(s):" in format_task_list(retrieved)


def test_count_says_when_only_the_first_tasks_are_listed():
    formatted = format_task_list({"tasks": [_task("Quiz")], "total": 150})

    assert formatted.startswith("You have 150 task(s). The first 1:")


def test_title_with_line_breaks_stays_on_one_line():
    formatted = format_task_list(
        {"tasks": [_task("Lab report\n- fake line")], "total": 1}
    )

    assert formatted.splitlines() == [
        "You have 1 task(s):",
        "- Lab report - fake line (exam, todo, medium priority) — No deadline",
    ]
