"""The MCP server for the AI service (app/routers/mcp_server.py).

Calls go through the real HTTP app (internal-key check, MCP transport, tools),
as plain JSON-RPC requests like the AI service's MCP client sends them.
"""

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient
from app.routers.mcp_server import TASK_NOT_FOUND, UNKNOWN_STUDENT
from tests.conftest import TEST_INTERNAL_KEY

MCP_URL = "/internal/v1/mcp"
UNKNOWN_ID = "00000000-0000-4000-8000-000000000000"


def student_id(api: TestClient, headers: dict[str, str]) -> str:
    return api.get("/api/v1/users/me", headers=headers).json()["id"]


def mcp_headers(student: str, key: str | None = TEST_INTERNAL_KEY) -> dict[str, str]:
    headers = {"Accept": "application/json, text/event-stream", "X-Student-ID": student}
    if key is not None:
        headers["X-Internal-API-Key"] = key
    return headers


def rpc(api: TestClient, headers: dict[str, str], method: str, params: dict[str, Any]) -> Any:
    response = api.post(MCP_URL, headers=headers, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
    assert response.status_code == 200, response.text
    body = response.json()
    assert "error" not in body, body
    return body["result"]


def call(api: TestClient, student: str, tool: str, **arguments: Any) -> Any:
    """The tool's result; fails the test if the tool reported an error."""
    result = rpc(api, mcp_headers(student), "tools/call", {"name": tool, "arguments": arguments})
    assert not result.get("isError"), result
    return result["structuredContent"]


def call_error(api: TestClient, student: str, tool: str, **arguments: Any) -> str:
    """The tool's error message; fails the test if the call succeeded."""
    result = rpc(api, mcp_headers(student), "tools/call", {"name": tool, "arguments": arguments})
    assert result.get("isError"), result
    return error_text(result, tool)


def error_text(result: Any, tool: str) -> str:
    # The SDK puts "Error executing tool <name>: " before the tool's own message.
    return result["content"][0]["text"].removeprefix(f"Error executing tool {tool}: ")


def create_task(api: TestClient, headers: dict[str, str], **fields: Any) -> dict[str, Any]:
    response = api.post("/api/v1/tasks", headers=headers, json={"title": "Task", **fields})
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture
def ada_id(api: TestClient, ada: dict[str, str]) -> str:
    return student_id(api, ada)


@pytest.fixture
def bob_id(api: TestClient, bob: dict[str, str]) -> str:
    return student_id(api, bob)


# --- Access ---------------------------------------------------------------------


@pytest.mark.parametrize("key", [None, "", "wrong-key-of-the-same-kind-but-not-the-real-one"])
def test_a_request_without_the_internal_key_is_401(api: TestClient, ada_id: str, key: str | None) -> None:
    response = api.post(
        MCP_URL,
        headers=mcp_headers(ada_id, key=key),
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
    )
    assert response.status_code == 401
    assert response.json() == {"detail": "Missing or wrong X-Internal-API-Key."}


@pytest.mark.parametrize("student", ["", "not-a-uuid", "1"])
def test_a_request_without_a_student_id_is_400(api: TestClient, student: str) -> None:
    response = api.post(
        MCP_URL,
        headers=mcp_headers(student),
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
    )
    assert response.status_code == 400


def test_an_unknown_student_is_a_tool_error(api: TestClient) -> None:
    assert call_error(api, UNKNOWN_ID, "list_tasks") == UNKNOWN_STUDENT


def test_only_the_agreed_tools_exist_and_none_takes_an_identity(api: TestClient, ada_id: str) -> None:
    tools = rpc(api, mcp_headers(ada_id), "tools/list", {})["tools"]

    assert {tool["name"] for tool in tools} == {"list_tasks", "get_task", "get_availability", "list_documents"}
    for tool in tools:
        arguments = set(tool["inputSchema"].get("properties", {}))
        assert not arguments & {"student_id", "timezone", "timezone_str", "ctx"}, tool["name"]
    assert all(tool["annotations"]["readOnlyHint"] for tool in tools)


@pytest.mark.parametrize("tool", ["create_task", "create_proposed_task", "update_task", "delete_task"])
def test_the_ai_has_no_tools_that_write(api: TestClient, ada: dict[str, str], ada_id: str, tool: str) -> None:
    task = create_task(api, ada, title="Keep me")
    arguments = {"task_id": task["id"], "title": "Changed", "status": "done"}

    result = rpc(api, mcp_headers(ada_id), "tools/call", {"name": tool, "arguments": arguments})

    assert result.get("isError")
    assert api.get("/api/v1/tasks", headers=ada).json() == [task]


# --- list_tasks and get_task ------------------------------------------------------


def test_list_tasks_returns_only_the_students_tasks_like_the_rest_api(
    api: TestClient, ada: dict[str, str], bob: dict[str, str], ada_id: str
) -> None:
    create_task(api, ada, title="Later", due_at="2026-12-10T10:00:00Z")
    create_task(api, ada, title="No deadline")
    create_task(api, ada, title="Sooner", due_date_only=True, due_date="2026-12-01")
    create_task(api, bob, title="Bob's task")

    result = call(api, ada_id, "list_tasks")

    assert [task["title"] for task in result["tasks"]] == ["Sooner", "Later", "No deadline"]
    assert result["total"] == 3
    # The same JSON as GET tasks, so the AI sees the app's field names and values.
    assert result["tasks"] == api.get("/api/v1/tasks", headers=ada).json()


def test_list_tasks_filters_and_limits(api: TestClient, ada: dict[str, str], ada_id: str) -> None:
    done = create_task(api, ada, title="Done", course="PHYS 102")
    api.patch(f"/api/v1/tasks/{done['id']}", headers=ada, json={"status": "done"})
    create_task(api, ada, title="Open physics", course="PHYS 102", due_at="2026-12-01T10:00:00Z")
    create_task(api, ada, title="Open maths", course="MATH 201", due_at="2026-12-02T10:00:00Z")

    def titles(**filters: Any) -> list[str]:
        return [task["title"] for task in call(api, ada_id, "list_tasks", **filters)["tasks"]]

    assert titles(status="done") == ["Done"]
    assert titles(course="PHYS 102", status="todo") == ["Open physics"]
    limited = call(api, ada_id, "list_tasks", limit=1)
    assert [task["title"] for task in limited["tasks"]] == ["Open physics"]
    assert limited["total"] == 3
    # Capitalized or unknown values are refused, not silently ignored.
    assert call_error(api, ada_id, "list_tasks", status="Completed")
    assert call_error(api, ada_id, "list_tasks", limit=0)


def test_get_task_only_finds_the_students_own_tasks(
    api: TestClient, ada: dict[str, str], bob: dict[str, str], ada_id: str
) -> None:
    mine = create_task(api, ada, title="Mine", description="Exercises 4.1 to 4.6")
    bobs = create_task(api, bob, title="Bob's")

    assert call(api, ada_id, "get_task", task_id=mine["id"]) == mine
    # Another student's task looks exactly like a missing one.
    assert call_error(api, ada_id, "get_task", task_id=bobs["id"]) == TASK_NOT_FOUND
    assert call_error(api, ada_id, "get_task", task_id=UNKNOWN_ID) == TASK_NOT_FOUND
    assert call_error(api, ada_id, "get_task", task_id="not-an-id") == TASK_NOT_FOUND


def test_a_student_id_argument_from_the_model_is_ignored(
    api: TestClient, bob: dict[str, str], ada_id: str, bob_id: str
) -> None:
    create_task(api, bob, title="Bob's secret")

    # E.g. a prompt injection: the model passes Bob's id, the header says Ada.
    result = call(api, ada_id, "list_tasks", student_id=bob_id)
    assert result == {"tasks": [], "total": 0}


def test_the_rest_api_doesnt_accept_the_internal_key_or_serve_mcp(api: TestClient, ada_id: str) -> None:
    # The MCP path isn't under /api/v1, and the internal key isn't a student token.
    response = api.post(
        "/api/v1/mcp", headers=mcp_headers(ada_id), json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    )
    assert response.status_code == 404
    response = api.get("/api/v1/tasks", headers={"X-Internal-API-Key": TEST_INTERNAL_KEY, "X-Student-ID": ada_id})
    assert response.status_code == 401
    assert json.loads(response.text) == {"detail": "Please sign in again."}


# --- get_availability (Sprint 3, contract v0.5) ----------------------------------


def test_get_availability_gives_the_free_times_in_local_time(
    api: TestClient, ada: dict[str, str], ada_id: str, bob_id: str
) -> None:
    slots = [
        {"day": "wednesday", "start_time": "14:00", "end_time": "16:00"},
        {"day": "monday", "start_time": "09:00", "end_time": "12:00"},
    ]
    assert api.put("/api/v1/availability", json={"slots": slots}, headers=ada).status_code == 200

    result = call(api, ada_id, "get_availability")

    assert result["slots"] == [slots[1], slots[0]]
    assert result["uses_default"] is False
    # Bob has none: the planner's default day applies.
    assert call(api, bob_id, "get_availability") == {
        "slots": [], "uses_default": True, "default_day": {"start_time": "09:00", "end_time": "21:00"},
    }
