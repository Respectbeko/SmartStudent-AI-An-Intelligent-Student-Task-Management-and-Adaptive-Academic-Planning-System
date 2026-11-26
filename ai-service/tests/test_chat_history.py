import json
from types import SimpleNamespace

from app.agents import task_extraction
from app.chat_history import (
    MAX_HISTORY_MESSAGE_CHARS,
    MAX_HISTORY_MESSAGES,
    prepare_history,
)
from app.schemas.chat import ChatRequest


STUDENT_ID = "3f8c2a4e-9b1d-4c7e-8a2f-6d5b4c3a2e1f"
TIMEZONE = "Europe/Istanbul"
VALID_TIME = "2026-11-25T09:00:00Z"


def test_empty_history_is_allowed():
    assert prepare_history(None) == []
    assert prepare_history([]) == []


def test_history_order_is_preserved():
    history = [
        {"role": "user", "content": "First"},
        {"role": "assistant", "content": "Second"},
        {"role": "user", "content": "Third"},
    ]

    assert prepare_history(history) == history


def test_current_message_is_not_duplicated():
    history = [
        {"role": "user", "content": "I have a database project."},
        {"role": "assistant", "content": "I identified one task."},
        {"role": "user", "content": "  The second one is due Friday.  "},
    ]

    prepared = prepare_history(
        history,
        current_message="The second one is due Friday.",
    )

    assert prepared == [
        {"role": "user", "content": "I have a database project."},
        {"role": "assistant", "content": "I identified one task."},
    ]


def test_history_is_bounded():
    history = [
        {"role": "user", "content": f"message {index}"}
        for index in range(MAX_HISTORY_MESSAGES + 5)
    ]

    prepared = prepare_history(history)

    assert len(prepared) == MAX_HISTORY_MESSAGES
    assert prepared[0]["content"] == "message 5"


def test_long_history_message_is_truncated():
    history = [
        {"role": "user", "content": "x" * (MAX_HISTORY_MESSAGE_CHARS + 50)}
    ]

    prepared = prepare_history(history)

    assert len(prepared[0]["content"]) == MAX_HISTORY_MESSAGE_CHARS


def test_invalid_history_entries_are_dropped():
    history = [
        {"role": "system", "content": "not a chat role"},
        {"role": "user", "content": ""},
        {"role": "user", "content": 123},
        {"role": "assistant", "content": "kept"},
    ]

    assert prepare_history(history) == [
        {"role": "assistant", "content": "kept"}
    ]


def test_history_is_sent_to_ollama_in_order(monkeypatch):
    captured = {}

    class FakeClient:
        def __init__(self, host, timeout=None):
            pass

        def chat(self, **kwargs):
            captured["messages"] = kwargs["messages"]

            return SimpleNamespace(
                message=SimpleNamespace(
                    content=json.dumps(
                        {"proposals": [], "warnings": []}
                    )
                )
            )

    monkeypatch.setattr(task_extraction, "Client", FakeClient)

    history = [
        {"role": "user", "content": "I have a database project."},
        {
            "role": "assistant",
            "content": "I identified one potential academic task.",
        },
    ]
    current = "The second one is due Friday."

    result = task_extraction.extract_task_proposals(
        student_text=current,
        timezone_name=TIMEZONE,
        current_time_utc=VALID_TIME,
        history=history,
    )

    messages = captured["messages"]

    assert result.proposals == []
    assert messages[0]["role"] == "system"
    assert messages[1:3] == history
    assert messages[-1] == {"role": "user", "content": current}


def test_empty_history_still_sends_current_message(monkeypatch):
    captured = {}

    class FakeClient:
        def __init__(self, host, timeout=None):
            pass

        def chat(self, **kwargs):
            captured["messages"] = kwargs["messages"]

            return SimpleNamespace(
                message=SimpleNamespace(
                    content=json.dumps(
                        {"proposals": [], "warnings": []}
                    )
                )
            )

    monkeypatch.setattr(task_extraction, "Client", FakeClient)

    task_extraction.extract_task_proposals(
        student_text="I have an exam tomorrow.",
        timezone_name=TIMEZONE,
        current_time_utc=VALID_TIME,
        history=[],
    )

    assert len(captured["messages"]) == 2
    assert captured["messages"][0]["role"] == "system"
    assert captured["messages"][-1] == {
        "role": "user",
        "content": "I have an exam tomorrow.",
    }


def test_chat_request_without_history_is_compatible():
    request = ChatRequest.model_validate(
        {
            "student_id": STUDENT_ID,
            "conversation_id": "0b1c2d3e-4f5a-6b7c-8d9e-0f1a2b3c4d5e",
            "message": "I have an exam tomorrow.",
            "document_ids": None,
            "timezone": TIMEZONE,
            "current_time_utc": VALID_TIME,
        }
    )

    assert request.history == []
