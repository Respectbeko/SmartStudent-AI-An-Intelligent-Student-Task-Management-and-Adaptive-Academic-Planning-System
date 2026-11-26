import json
import logging
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from ollama import ResponseError

from app import config, main
from app.agents import task_extraction
from app.errors import AI_UNAVAILABLE, OllamaUnavailableError


STUDENT_ID = "3f8c2a4e-9b1d-4c7e-8a2f-6d5b4c3a2e1f"
INTERNAL_KEY = "test-internal-key-not-a-real-secret"
TIMEZONE = "Europe/Istanbul"
VALID_TIME = "2026-11-25T09:00:00Z"

HEADERS = {
    "X-Internal-API-Key": INTERNAL_KEY,
    "X-Student-ID": STUDENT_ID,
    "X-Timezone": TIMEZONE,
}

EXTRACT_BODY = {
    "student_id": STUDENT_ID,
    "message": "I have a Database project due December 4.",
    "timezone": TIMEZONE,
    "current_time_utc": VALID_TIME,
}

CHAT_BODY = {
    "student_id": STUDENT_ID,
    "conversation_id": "0b1c2d3e-4f5a-6b7c-8d9e-0f1a2b3c4d5e",
    "message": "I have an exam tomorrow.",
    "history": [],
    "document_ids": None,
    "timezone": TIMEZONE,
    "current_time_utc": VALID_TIME,
}


def _fake_client(response=None, error=None, captured=None):
    class FakeClient:
        def __init__(self, host, timeout=None):
            self.host = host
            self.timeout = timeout

            if captured is not None:
                captured["host"] = host
                captured["timeout"] = timeout

        def chat(self, **kwargs):
            if captured is not None:
                captured["chat"] = kwargs

            if error is not None:
                raise error

            return SimpleNamespace(
                message=SimpleNamespace(
                    content=response,
                )
            )

    return FakeClient


def test_successful_ollama_response(monkeypatch):
    captured = {}
    response = json.dumps(
        {
            "proposals": [
                {
                    "title": "Database Project",
                    "category": "Project",
                    "priority": "high",
                }
            ],
            "warnings": [],
        }
    )

    monkeypatch.setattr(
        task_extraction,
        "Client",
        _fake_client(response=response, captured=captured),
    )

    result = task_extraction.extract_task_proposals(
        student_text="I have a Database project.",
        timezone_name=TIMEZONE,
        current_time_utc=VALID_TIME,
    )

    assert [proposal.title for proposal in result.proposals] == [
        "Database Project"
    ]
    assert captured["timeout"] == config.OLLAMA_TIMEOUT_SECONDS
    assert captured["chat"]["model"] == config.OLLAMA_MODEL


def test_connection_refused_raises_controlled_error(monkeypatch):
    monkeypatch.setattr(
        task_extraction,
        "Client",
        _fake_client(error=ConnectionError("connection refused")),
    )

    with pytest.raises(OllamaUnavailableError):
        task_extraction.extract_task_proposals(
            student_text="I have a Database project.",
            timezone_name=TIMEZONE,
            current_time_utc=VALID_TIME,
        )


def test_model_not_found_raises_controlled_error(monkeypatch):
    monkeypatch.setattr(
        task_extraction,
        "Client",
        _fake_client(error=ResponseError("model not found", 404)),
    )

    with pytest.raises(OllamaUnavailableError):
        task_extraction.extract_task_proposals(
            student_text="I have a Database project.",
            timezone_name=TIMEZONE,
            current_time_utc=VALID_TIME,
        )


def test_timeout_raises_controlled_error(monkeypatch):
    monkeypatch.setattr(
        task_extraction,
        "Client",
        _fake_client(error=httpx.TimeoutException("timed out")),
    )

    with pytest.raises(OllamaUnavailableError):
        task_extraction.extract_task_proposals(
            student_text="I have a Database project.",
            timezone_name=TIMEZONE,
            current_time_utc=VALID_TIME,
        )


def test_empty_model_response_is_not_a_crash(monkeypatch):
    monkeypatch.setattr(
        task_extraction,
        "Client",
        _fake_client(response=None),
    )

    result = task_extraction.extract_task_proposals(
        student_text="I have a Database project.",
        timezone_name=TIMEZONE,
        current_time_utc=VALID_TIME,
    )

    assert result.proposals == []
    assert result.warnings


def test_extract_endpoint_returns_safe_503(monkeypatch, caplog):
    monkeypatch.setattr(config, "INTERNAL_API_KEY", INTERNAL_KEY)
    monkeypatch.setattr(
        task_extraction,
        "Client",
        _fake_client(error=ConnectionError("connection refused")),
    )

    client = TestClient(main.app)

    with caplog.at_level(logging.WARNING):
        response = client.post(
            "/internal/v1/extract-tasks",
            json=EXTRACT_BODY,
            headers=HEADERS,
        )

    assert response.status_code == 503
    assert response.json() == {"detail": AI_UNAVAILABLE}

    # No internal exception, secret, student text, or model output leaks.
    for leaked in (
        "ConnectionError",
        "connection refused",
        EXTRACT_BODY["message"],
        INTERNAL_KEY,
    ):
        assert leaked not in response.text
        assert leaked not in caplog.text


def test_chat_endpoint_returns_safe_503_when_ollama_fails(monkeypatch):
    monkeypatch.setattr(config, "INTERNAL_API_KEY", INTERNAL_KEY)
    monkeypatch.setattr(
        task_extraction,
        "Client",
        _fake_client(error=ResponseError("model not found", 404)),
    )

    client = TestClient(main.app)

    response = client.post(
        "/internal/v1/chat",
        json=CHAT_BODY,
        headers=HEADERS,
    )

    assert response.status_code == 503
    assert response.json() == {"detail": AI_UNAVAILABLE}
    assert "model not found" not in response.text
    assert CHAT_BODY["message"] not in response.text
