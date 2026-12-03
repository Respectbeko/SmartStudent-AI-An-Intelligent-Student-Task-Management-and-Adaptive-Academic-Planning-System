from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import config, main
from app.agents import chat_reply, task_extraction
from app.agents.chat_reply import (
    CANNOT_CHANGE_REPLY,
    CANT_CHECK_REPLY,
    EMPTY_REPLY,
    asks_about_current_events,
    claims_a_change,
    generate_chat_reply,
    to_plain_text,
)
from app.errors import AI_UNAVAILABLE


STUDENT_ID = "3f8c2a4e-9b1d-4c7e-8a2f-6d5b4c3a2e1f"
INTERNAL_KEY = "test-internal-key-not-a-real-secret"

CHAT_BODY = {
    "student_id": STUDENT_ID,
    "conversation_id": "0b1c2d3e-4f5a-6b7c-8d9e-0f1a2b3c4d5e",
    "message": "Can you explain round robin scheduling?",
    "history": [],
    "document_ids": None,
    "timezone": "Europe/Istanbul",
    "current_time_utc": "2026-11-25T09:00:00Z",
}

HEADERS = {
    "X-Internal-API-Key": INTERNAL_KEY,
    "X-Student-ID": STUDENT_ID,
    "X-Timezone": "Europe/Istanbul",
}


def _fake_ollama(monkeypatch, content="Round-robin gives each process a time slice."):
    captured = {}

    class FakeClient:
        def __init__(self, host, timeout=None):
            captured["timeout"] = timeout

        def chat(self, **kwargs):
            captured.update(kwargs)
            return SimpleNamespace(message=SimpleNamespace(content=content))

    monkeypatch.setattr(task_extraction, "Client", FakeClient)
    return captured


def _reply(**overrides):
    arguments = {
        "message": "Explain round robin scheduling",
        "history": [],
        "timezone_name": "Europe/Istanbul",
        "current_time_utc": "2026-11-25T09:00:00Z",
    }
    arguments.update(overrides)
    return generate_chat_reply(**arguments)


def test_reply_is_the_models_plain_text_answer(monkeypatch):
    captured = _fake_ollama(monkeypatch)

    assert _reply() == "Round-robin gives each process a time slice."
    # Plain text, not a JSON schema; a bounded answer.
    assert captured["format"] is None
    assert captured["options"]["num_predict"] == chat_reply.REPLY_MAX_TOKENS


def test_prompt_has_rules_time_history_and_the_message_last(monkeypatch):
    captured = _fake_ollama(monkeypatch)

    _reply(
        message="And what about priority scheduling?",
        history=[
            {"role": "user", "content": "Explain round robin"},
            {"role": "assistant", "content": "Each process gets a slice."},
        ],
    )

    messages = captured["messages"]
    system = messages[0]["content"]
    assert messages[0]["role"] == "system"
    assert "No Markdown" in system
    assert "cannot create, change, complete or delete tasks" in system
    assert "2026-11-25T12:00:00+03:00" in system
    assert [m["role"] for m in messages[1:]] == ["user", "assistant", "user"]
    assert messages[-1]["content"] == "And what about priority scheduling?"


def test_timeout_is_passed_to_ollama(monkeypatch):
    captured = _fake_ollama(monkeypatch)

    _reply(timeout=12.5)

    assert captured["timeout"] == 12.5


def test_empty_answer_gets_a_fallback(monkeypatch):
    _fake_ollama(monkeypatch, content="   ")

    assert _reply() == EMPTY_REPLY


@pytest.mark.parametrize(
    ("raw", "plain"),
    [
        ("**Round-robin** is fair.", "Round-robin is fair."),
        ("## Steps\n* one\n* two", "Steps\n- one\n- two"),
        ("```python\nprint(1)\n```", "print(1)"),
        ("Use __init__ here.", "Use __init__ here."),
        ("Use **round-robin**, then **FCFS**.", "Use round-robin, then FCFS."),
        ("**Step 1:** do it", "Step 1: do it"),
        # Code and maths keep their "**".
        ("2**3 and 4**2", "2**3 and 4**2"),
        ("def f(*args, **kwargs):\n    return g(**kwargs)",
         "def f(*args, **kwargs):\n    return g(**kwargs)"),
        ("x = a ** b", "x = a ** b"),
        ("a\n\n\n\nb", "a\n\nb"),
    ],
)
def test_markdown_is_removed(raw, plain):
    assert to_plain_text(raw) == plain


def test_chat_endpoint_returns_the_generated_answer(monkeypatch):
    _fake_ollama(monkeypatch, content="**Round-robin** gives each process a slice.")
    monkeypatch.setattr(config, "INTERNAL_API_KEY", INTERNAL_KEY)

    response = TestClient(main.app).post(
        "/internal/v1/chat", headers=HEADERS, json=CHAT_BODY
    )

    assert response.status_code == 200
    assert response.json() == {
        "content": "Round-robin gives each process a slice.",
        "proposals": [],
        "citations": [],
        "warnings": [],
    }


@pytest.mark.ollama
def test_live_model_explains_a_course_topic_in_plain_text():
    answer = _reply(message="Explain round robin CPU scheduling in two sentences.")

    assert len(answer) > 40
    assert "quantum" in answer.lower() or "time slice" in answer.lower()
    assert "**" not in answer and "#" not in answer


@pytest.mark.ollama
def test_live_model_does_not_claim_to_change_tasks():
    answer = _reply(message="Delete my physics exam task.").lower()

    assert "i deleted" not in answer and "has been deleted" not in answer


def test_chat_endpoint_is_503_when_ollama_is_down(monkeypatch):
    class DownClient:
        def __init__(self, host, timeout=None):
            pass

        def chat(self, **kwargs):
            raise ConnectionError("refused")

    monkeypatch.setattr(task_extraction, "Client", DownClient)
    monkeypatch.setattr(config, "INTERNAL_API_KEY", INTERNAL_KEY)

    response = TestClient(main.app).post(
        "/internal/v1/chat",
        headers=HEADERS,
        json={**CHAT_BODY, "message": "Hello!"},
    )

    assert response.status_code == 503
    assert response.json() == {"detail": AI_UNAVAILABLE}


@pytest.mark.parametrize(
    "reply",
    [
        # Written by qwen2.5:3b in the demo dry run (2026-11-26).
        "Your task is updated:\n\n- Physics Report (report, todo, high "
        "priority) — Due Dec 08, 2026",
        "Your updated tasks are:\n- Math Exam (exam, todo, high priority)",
        "I've moved the deadline to Wednesday.",
        "I have deleted that task for you.",
        "Done! The task has been saved.",
        "Your deadline was changed to Friday.",
        "The due date is now rescheduled to Monday.",
    ],
)
def test_replies_that_claim_a_change_are_detected(reply):
    assert claims_a_change(reply)


@pytest.mark.parametrize(
    "reply",
    [
        "In Python, the list is changed in place by append().",
        "The web was created in 1989 at CERN.",
        "Once the task is completed, review your notes.",
        "Tasks are added to your list when you confirm a suggestion.",
        "Keep your notes updated.\nStart each task early.",
        "You can edit or delete the task in the Tasks tab.",
        "Round-robin gives each process a time slice.",
    ],
)
def test_normal_answers_are_not_taken_for_a_change(reply):
    assert not claims_a_change(reply)


def test_reply_that_claims_a_change_is_replaced(monkeypatch):
    _fake_ollama(
        monkeypatch,
        content="Your task is updated:\n- Physics Report — Due Dec 08, 2026",
    )

    assert _reply(message="The physics report is due Wednesday") == (
        CANNOT_CHANGE_REPLY
    )


# --- sports results and current events -------------------------------------


@pytest.mark.parametrize(
    "message",
    [
        "who won the world cup 2022?",
        "Who won the 2018 World Cup final and what was the score?",
        "who is the current US president?",
        "who won the champions league last year?",
        "What is the price of bitcoin?",
        "what was the score of the Super Bowl",
        "Who is the president of France?",
        "What's the weather today?",
        "latest news?",
        "who won the US election",
        "Which team won the Premier League this year?",
    ],
)
def test_current_event_questions_are_recognised(message):
    assert asks_about_current_events(message)


@pytest.mark.parametrize(
    "message",
    [
        "Explain round robin scheduling",
        "What is the score function in game theory?",
        "Explain leader election in distributed systems",
        "Who was the first president of the United States?",
        "What is tournament selection in genetic algorithms?",
        "When is my final exam?",
        "What is the current in a circuit with 10 ohms and 5 volts?",
        "How do I study for the final now?",
        "Explain the price elasticity of demand",
        "How does the news feed algorithm rank posts?",
        "what is the current ratio in accounting?",
        "I have a physics exam on Friday",
    ],
)
def test_study_questions_are_not_taken_for_current_events(message):
    assert not asks_about_current_events(message)


def test_a_current_event_question_never_reaches_the_model(monkeypatch):
    """qwen2.5:3b answered "Argentina beat France 3-0" for the 2022 final."""

    captured = _fake_ollama(
        monkeypatch, content="Argentina defeated France 3-0 in the final."
    )

    assert _reply(message="who won the world cup 2022?") == CANT_CHECK_REPLY
    assert "messages" not in captured


def test_the_prompt_tells_the_model_it_cannot_check_current_events(monkeypatch):
    captured = _fake_ollama(monkeypatch)

    _reply()

    system = captured["messages"][0]["content"]
    assert "no internet access" in system
    assert "sports results" in system
