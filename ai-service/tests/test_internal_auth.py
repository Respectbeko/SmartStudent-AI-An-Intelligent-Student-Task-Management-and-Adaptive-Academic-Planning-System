import asyncio
import logging

import pytest
from fastapi.testclient import TestClient

from app import config, main
from app.agents import chat_orchestrator
from app.mcp import client as mcp_client
from app.schemas.proposal import ProposalResponse, TaskProposal


STUDENT_ID = "3f8c2a4e-9b1d-4c7e-8a2f-6d5b4c3a2e1f"
OTHER_STUDENT_ID = "9a7b6c5d-4e3f-4a2b-9c8d-7e6f5a4b3c2d"
INTERNAL_KEY = "test-internal-key-not-a-real-secret"
VALID_TIME = "2026-11-25T09:00:00Z"

CHAT_BODY = {
    "student_id": STUDENT_ID,
    "conversation_id": "0b1c2d3e-4f5a-6b7c-8d9e-0f1a2b3c4d5e",
    "message": "What tasks do I have?",
    "history": [],
    "document_ids": None,
    "timezone": "Europe/Istanbul",
    "current_time_utc": VALID_TIME,
}

EXTRACT_BODY = {
    "student_id": STUDENT_ID,
    "message": "I have a Database project due December 4.",
    "timezone": "Europe/Istanbul",
    "current_time_utc": VALID_TIME,
}

VALID_HEADERS = {
    "X-Internal-API-Key": INTERNAL_KEY,
    "X-Student-ID": STUDENT_ID,
    "X-Timezone": "Europe/Istanbul",
}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(config, "INTERNAL_API_KEY", INTERNAL_KEY)
    return TestClient(main.app)


@pytest.fixture(autouse=True)
def stub_ai(monkeypatch):
    """Keep the endpoint tests away from Ollama and the MCP server."""

    captured: dict = {}

    def fake_extract(**kwargs):
        captured["extract"] = kwargs
        return ProposalResponse(
            proposals=[TaskProposal(title="Database Project")]
        )

    async def fake_retrieve(**kwargs):
        captured["retrieve"] = kwargs
        return {"tasks": [], "total": 0}

    monkeypatch.setattr(main, "extract_task_proposals", fake_extract)
    monkeypatch.setattr(main, "retrieve_tasks_if_needed", fake_retrieve)

    return captured


@pytest.mark.parametrize(
    "path,body",
    [
        ("/internal/v1/extract-tasks", EXTRACT_BODY),
        ("/internal/v1/chat", CHAT_BODY),
    ],
)
def test_missing_api_key_returns_401(client, path, body):
    headers = {
        "X-Student-ID": STUDENT_ID,
        "X-Timezone": "Europe/Istanbul",
    }

    response = client.post(path, json=body, headers=headers)

    assert response.status_code == 401


@pytest.mark.parametrize(
    "path,body",
    [
        ("/internal/v1/extract-tasks", EXTRACT_BODY),
        ("/internal/v1/chat", CHAT_BODY),
    ],
)
def test_wrong_api_key_returns_401(client, path, body, caplog):
    headers = {**VALID_HEADERS, "X-Internal-API-Key": "wrong-key"}

    with caplog.at_level(logging.WARNING):
        response = client.post(path, json=body, headers=headers)

    assert response.status_code == 401
    assert "wrong-key" not in response.text
    assert "wrong-key" not in caplog.text


def test_missing_student_header_returns_400(client):
    headers = {
        "X-Internal-API-Key": INTERNAL_KEY,
        "X-Timezone": "Europe/Istanbul",
    }

    response = client.post(
        "/internal/v1/extract-tasks",
        json=EXTRACT_BODY,
        headers=headers,
    )

    assert response.status_code == 400


def test_invalid_student_header_returns_400(client):
    headers = {**VALID_HEADERS, "X-Student-ID": "not-a-uuid"}

    response = client.post(
        "/internal/v1/extract-tasks",
        json=EXTRACT_BODY,
        headers=headers,
    )

    assert response.status_code == 400


def test_student_id_mismatch_returns_400(client):
    headers = {**VALID_HEADERS, "X-Student-ID": OTHER_STUDENT_ID}

    response = client.post(
        "/internal/v1/extract-tasks",
        json=EXTRACT_BODY,
        headers=headers,
    )

    assert response.status_code == 400


def test_invalid_body_timezone_returns_422(client):
    body = {**EXTRACT_BODY, "timezone": "Not/AZone"}

    response = client.post(
        "/internal/v1/extract-tasks",
        json=body,
        headers=VALID_HEADERS,
    )

    assert response.status_code == 422


def test_invalid_timezone_header_returns_422(client):
    headers = {**VALID_HEADERS, "X-Timezone": "Not/AZone"}

    response = client.post(
        "/internal/v1/extract-tasks",
        json=EXTRACT_BODY,
        headers=headers,
    )

    assert response.status_code == 422


def test_naive_timestamp_returns_422(client):
    body = {**EXTRACT_BODY, "current_time_utc": "2026-11-25T09:00:00"}

    response = client.post(
        "/internal/v1/extract-tasks",
        json=body,
        headers=VALID_HEADERS,
    )

    assert response.status_code == 422


def test_missing_timestamp_returns_422(client):
    body = {
        key: value
        for key, value in EXTRACT_BODY.items()
        if key != "current_time_utc"
    }

    response = client.post(
        "/internal/v1/extract-tasks",
        json=body,
        headers=VALID_HEADERS,
    )

    assert response.status_code == 422


def test_missing_timezone_header_is_allowed(client):
    headers = {
        "X-Internal-API-Key": INTERNAL_KEY,
        "X-Student-ID": STUDENT_ID,
    }

    response = client.post(
        "/internal/v1/extract-tasks",
        json=EXTRACT_BODY,
        headers=headers,
    )

    assert response.status_code == 200


def test_unset_server_key_returns_503(client, monkeypatch):
    monkeypatch.setattr(config, "INTERNAL_API_KEY", "")

    response = client.post(
        "/internal/v1/extract-tasks",
        json=EXTRACT_BODY,
        headers=VALID_HEADERS,
    )

    assert response.status_code == 503


def test_health_is_public(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}


def test_authenticated_extract_returns_proposals(client):
    response = client.post(
        "/internal/v1/extract-tasks",
        json=EXTRACT_BODY,
        headers=VALID_HEADERS,
    )

    assert response.status_code == 200
    assert response.json()["proposals"][0]["title"] == "Database Project"


def test_authenticated_chat_returns_content(client, stub_ai):
    # Both intents: retrieval and a possible new task, so both stubs run.
    body = {
        **CHAT_BODY,
        "message": "I have an exam next week. What other tasks do I have?",
    }

    response = client.post(
        "/internal/v1/chat",
        json=body,
        headers=VALID_HEADERS,
    )

    assert response.status_code == 200

    body = response.json()

    assert body["content"]
    assert body["proposals"][0]["title"] == "Database Project"
    assert stub_ai["retrieve"]["student_id"] == STUDENT_ID
    assert stub_ai["retrieve"]["timezone"] == "Europe/Istanbul"


def test_mcp_headers_include_timezone(monkeypatch):
    monkeypatch.setattr(mcp_client, "INTERNAL_API_KEY", "test-key")

    headers = mcp_client._build_headers(STUDENT_ID, "Europe/Istanbul")

    assert headers == {
        "X-Internal-API-Key": "test-key",
        "X-Student-ID": STUDENT_ID,
        "X-Timezone": "Europe/Istanbul",
    }


def test_orchestrator_passes_timezone_to_mcp(monkeypatch):
    captured = {}

    async def fake_list_student_tasks(**kwargs):
        captured.update(kwargs)
        return {"tasks": [], "total": 0}

    monkeypatch.setattr(
        chat_orchestrator,
        "list_student_tasks",
        fake_list_student_tasks,
    )

    result = asyncio.run(
        chat_orchestrator.retrieve_tasks_if_needed(
            "What tasks do I have?",
            STUDENT_ID,
            "Europe/Istanbul",
        )
    )

    assert result == {"tasks": [], "total": 0}
    assert captured["student_id"] == STUDENT_ID
    assert captured["timezone"] == "Europe/Istanbul"
