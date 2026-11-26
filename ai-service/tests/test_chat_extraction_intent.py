import pytest
from fastapi.testclient import TestClient

from app import config, main
from app.agents import chat_orchestrator
from app.schemas.proposal import ProposalResponse


STUDENT_ID = "3f8c2a4e-9b1d-4c7e-8a2f-6d5b4c3a2e1f"
INTERNAL_KEY = "test-internal-key-not-a-real-secret"

HEADERS = {
    "X-Internal-API-Key": INTERNAL_KEY,
    "X-Student-ID": STUDENT_ID,
    "X-Timezone": "Europe/Istanbul",
}

BASE_BODY = {
    "student_id": STUDENT_ID,
    "conversation_id": "0b1c2d3e-4f5a-6b7c-8d9e-0f1a2b3c4d5e",
    "history": [],
    "document_ids": None,
    "timezone": "Europe/Istanbul",
    "current_time_utc": "2026-11-25T09:00:00Z",
}


@pytest.fixture
def calls(monkeypatch):
    counts = {"extract": 0, "retrieve": 0}

    def fake_extract(**kwargs):
        counts["extract"] += 1
        return ProposalResponse()

    async def fake_list_student_tasks(**kwargs):
        counts["retrieve"] += 1
        return {"tasks": [], "total": 0}

    monkeypatch.setattr(main, "extract_task_proposals", fake_extract)
    # Keep the real retrieve_tasks_if_needed so the intent gate is exercised.
    monkeypatch.setattr(
        chat_orchestrator,
        "list_student_tasks",
        fake_list_student_tasks,
    )
    monkeypatch.setattr(config, "INTERNAL_API_KEY", INTERNAL_KEY)

    return counts


def _post(message: str):
    client = TestClient(main.app)
    return client.post(
        "/internal/v1/chat",
        json={**BASE_BODY, "message": message},
        headers=HEADERS,
    )


def test_task_list_question_does_not_call_ollama(calls):
    response = _post("What tasks do I have?")

    assert response.status_code == 200
    assert calls == {"extract": 0, "retrieve": 1}


def test_greeting_does_not_call_either_upstream(calls):
    response = _post("Hello, how are you?")

    assert response.status_code == 200
    assert calls == {"extract": 0, "retrieve": 0}


def test_unrelated_question_does_not_call_either_upstream(calls):
    response = _post("What's the weather like today?")

    assert response.status_code == 200
    assert calls == {"extract": 0, "retrieve": 0}


def test_academic_task_calls_extraction_only(calls):
    response = _post("I have an exam tomorrow.")

    assert response.status_code == 200
    assert calls == {"extract": 1, "retrieve": 0}


def test_message_with_both_intents_calls_both(calls):
    response = _post(
        "I have an exam next week. What other tasks do I have?"
    )

    assert response.status_code == 200
    assert calls == {"extract": 1, "retrieve": 1}
