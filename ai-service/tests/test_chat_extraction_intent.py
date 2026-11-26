import pytest
from fastapi.testclient import TestClient

from app import config, main
from app.agents import chat_orchestrator
from app.schemas.proposal import ProposalResponse, TaskProposal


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

GENERATED = "A generated answer."


@pytest.fixture
def calls(monkeypatch):
    counts = {"extract": 0, "retrieve": 0, "reply": 0}

    def fake_extract(**kwargs):
        counts["extract"] += 1
        return ProposalResponse()

    async def fake_list_student_tasks(**kwargs):
        counts["retrieve"] += 1
        return {"tasks": [], "total": 0}

    def fake_reply(**kwargs):
        counts["reply"] += 1
        return GENERATED

    monkeypatch.setattr(main, "extract_task_proposals", fake_extract)
    monkeypatch.setattr(main, "generate_chat_reply", fake_reply)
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
    assert calls == {"extract": 0, "retrieve": 1, "reply": 0}


def test_greeting_gets_a_generated_reply_only(calls):
    response = _post("Hello, how are you?")

    assert response.status_code == 200
    assert response.json()["content"] == GENERATED
    assert calls == {"extract": 0, "retrieve": 0, "reply": 1}


def test_general_question_gets_a_generated_reply_only(calls):
    response = _post("Can you explain round robin scheduling?")

    assert response.status_code == 200
    assert response.json()["content"] == GENERATED
    assert calls == {"extract": 0, "retrieve": 0, "reply": 1}


def test_task_message_without_a_found_task_falls_back_to_a_reply(calls):
    # The fake extraction finds nothing, so the model answers instead.
    response = _post("I have an exam tomorrow.")

    assert response.status_code == 200
    assert response.json()["content"] == GENERATED
    assert calls == {"extract": 1, "retrieve": 0, "reply": 1}


def test_found_task_keeps_the_template_reply(calls, monkeypatch):
    def fake_extract(**kwargs):
        calls["extract"] += 1
        return ProposalResponse(proposals=[TaskProposal(title="OS Exam")])

    monkeypatch.setattr(main, "extract_task_proposals", fake_extract)

    response = _post("I have an OS exam tomorrow.")

    assert response.status_code == 200
    assert "OS Exam" in response.json()["content"]
    assert calls == {"extract": 1, "retrieve": 0, "reply": 0}


def test_message_with_both_intents_calls_both(calls):
    response = _post(
        "I have an exam next week. What other tasks do I have?"
    )

    assert response.status_code == 200
    assert calls == {"extract": 1, "retrieve": 1, "reply": 0}


def test_no_reply_call_when_the_time_budget_is_used_up(calls, monkeypatch):
    # As if extraction had already used most of the time the backend waits.
    monkeypatch.setattr(config, "CHAT_TIME_BUDGET_SECONDS", 1.0)
    monkeypatch.setattr(config, "CHAT_REPLY_MIN_SECONDS", 15.0)

    response = _post("I have an exam tomorrow.")

    assert response.status_code == 200
    assert response.json()["content"] == main.NO_TIME_FOR_REPLY
    assert calls == {"extract": 1, "retrieve": 0, "reply": 0}


def test_reply_timeout_is_limited_by_the_remaining_budget(calls, monkeypatch):
    seen = {}

    def fake_reply(**kwargs):
        seen.update(kwargs)
        return "ok"

    monkeypatch.setattr(main, "generate_chat_reply", fake_reply)
    monkeypatch.setattr(config, "CHAT_TIME_BUDGET_SECONDS", 30.0)
    monkeypatch.setattr(config, "CHAT_REPLY_MIN_SECONDS", 5.0)

    _post("Hello!")

    assert 25.0 < seen["timeout"] <= 30.0
    assert seen["timezone_name"] == "Europe/Istanbul"
