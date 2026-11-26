import json
from types import SimpleNamespace

import pytest

from app.agents import task_extraction
from app.agents.chat_orchestrator import CHANGE_TASKS_REPLY, format_task_list
from app.agents.task_extraction import extract_task_proposals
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


# A task list as the chat endpoint shows it (format_task_list), for the
# conversation from the Sprint 2 demo dry run (2026-11-26).
MATH_EXAM_LIST = {
    "tasks": [
        {
            "title": "Math Exam",
            "category": "exam",
            "status": "todo",
            "priority": "high",
            "due_date_only": True,
            "due_date": "2026-12-04",
            "due_at": None,
        }
    ],
    "total": 1,
}

DRY_RUN_HISTORY = [
    {
        "role": "user",
        "content": "I have a math exam next Friday and a physics report due Monday",
    },
    {
        "role": "assistant",
        "content": (
            "I identified 2 potential academic task(s): Math Exam, "
            "Physics Report. Please review the proposals."
        ),
    },
    {"role": "user", "content": "What tasks do I have?"},
    {
        "role": "assistant",
        "content": format_task_list(MATH_EXAM_LIST, timezone=TIMEZONE),
    },
]


def test_task_list_reply_becomes_a_read_only_note():
    prepared = prepare_history(DRY_RUN_HISTORY)

    assert prepared[3] == {
        "role": "assistant",
        "content": (
            "(The app showed the student their saved tasks here, read only: "
            "Math Exam (exam, todo, high priority), due Dec 04, 2026.)"
        ),
    }
    # The other turns are unchanged.
    assert prepared[:3] == DRY_RUN_HISTORY[:3]


def test_only_the_task_list_part_of_a_combined_reply_is_rewritten():
    content = (
        format_task_list(MATH_EXAM_LIST, timezone=TIMEZONE)
        + "\n\n"
        + CHANGE_TASKS_REPLY
    )

    [prepared] = prepare_history([{"role": "assistant", "content": content}])

    assert prepared["content"].startswith("(The app showed the student")
    assert prepared["content"].endswith("\n\n" + CHANGE_TASKS_REPLY)
    assert "\n- " not in prepared["content"]


@pytest.mark.parametrize(
    "extra",
    [
        {"total": 1},
        {"total": 12},
        {"total": 1, "open_only": True, "checked": 1},
        {"total": 60, "open_only": True, "checked": 50},
    ],
)
def test_every_task_list_header_is_recognised(extra):
    content = format_task_list({"tasks": MATH_EXAM_LIST["tasks"], **extra})

    [prepared] = prepare_history([{"role": "assistant", "content": content}])

    assert prepared["content"] == (
        "(The app showed the student their saved tasks here, read only: "
        "Math Exam (exam, todo, high priority), due Dec 04, 2026.)"
    )


def test_long_task_list_is_rewritten_too():
    tasks = [
        {**MATH_EXAM_LIST["tasks"][0], "title": f"Task {number}"}
        for number in range(10)
    ]
    content = format_task_list({"tasks": tasks, "total": 12})

    [prepared] = prepare_history([{"role": "assistant", "content": content}])

    assert content.startswith("You have 12 ")
    assert prepared["content"].startswith("(The app showed the student")
    assert "Task 0 (" in prepared["content"]
    assert "Task 9 (" in prepared["content"]


@pytest.mark.parametrize(
    "content",
    [
        "You currently have no tasks.",
        "You have no unfinished tasks.",
        "Round-robin gives each process a time slice:\n- fair\n- simple",
        "You have 2 options:\n- review your notes\n- practise problems",
    ],
)
def test_other_assistant_text_is_kept(content):
    [prepared] = prepare_history([{"role": "assistant", "content": content}])

    assert prepared["content"] == content


def test_user_turns_are_never_rewritten():
    content = "You have 1 task(s):\n- Math Exam (exam, todo, high priority)"

    [prepared] = prepare_history([{"role": "user", "content": content}])

    assert prepared["content"] == content


@pytest.mark.ollama
@pytest.mark.parametrize(
    "message",
    [
        "The physics report is actually due Wednesday",
        "I have a physics report due Wednesday",
    ],
)
def test_live_model_extracts_a_task_after_a_task_list(message):
    # Before the read-only note, qwen2.5:3b returned no proposal here, and
    # the generated reply claimed "Your task is updated" (demo dry run).
    result = extract_task_proposals(
        message,
        timezone_name=TIMEZONE,
        current_time_utc="2026-11-26T19:10:00Z",
        history=DRY_RUN_HISTORY,
    )

    assert [p.title.casefold() for p in result.proposals] == ["physics report"]
    # Thursday 2026-11-26 in Istanbul: Wednesday is 2026-12-02.
    assert str(result.proposals[0].due_date) == "2026-12-02"
