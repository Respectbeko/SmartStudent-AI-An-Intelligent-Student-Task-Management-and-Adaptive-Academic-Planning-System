import asyncio

from app.agents import chat_orchestrator
from app.agents.chat_orchestrator import detect_chat_intents


def test_detects_request_to_list_tasks():
    result = detect_chat_intents("What tasks do I have?")

    assert result.retrieve_tasks is True
    assert result.extract_tasks is False


def test_detects_request_to_show_unfinished_tasks():
    result = detect_chat_intents("Show my unfinished tasks.")

    assert result.retrieve_tasks is True


def test_does_not_retrieve_tasks_for_new_task():
    result = detect_chat_intents(
        "I have a Database project due December 4."
    )

    assert result.retrieve_tasks is False
    assert result.extract_tasks is True


def test_detects_both_intents_in_one_message():
    result = detect_chat_intents(
        "I have an exam next week. What other tasks do I have?"
    )

    assert result.retrieve_tasks is True
    assert result.extract_tasks is True


def test_does_not_call_mcp_when_tasks_are_not_requested(monkeypatch):
    async def fake_list_student_tasks(**kwargs):
        raise AssertionError("MCP should not be called")

    monkeypatch.setattr(
        chat_orchestrator,
        "list_student_tasks",
        fake_list_student_tasks,
    )

    result = asyncio.run(
        chat_orchestrator.retrieve_tasks_if_needed(
            "I have a Database project due December 4.",
            "test-student-id",
        )
    )

    assert result == {}


def test_calls_mcp_when_tasks_are_requested(monkeypatch):
    expected = {"tasks": [], "total": 0}

    async def fake_list_student_tasks(**kwargs):
        return expected

    monkeypatch.setattr(
        chat_orchestrator,
        "list_student_tasks",
        fake_list_student_tasks,
    )

    result = asyncio.run(
        chat_orchestrator.retrieve_tasks_if_needed(
            "What tasks do I have?",
            "test-student-id",
        )
    )

    assert result == expected


from app.agents.chat_orchestrator import format_task_list


def test_formats_empty_task_list():
    result = format_task_list({"tasks": [], "total": 0})

    assert result == "You currently have no tasks."


def test_formats_task_with_date_only_deadline():
    task = {
        "title": "Database Project",
        "category": "Project",
        "status": "todo",
        "priority": "high",
        "due_date_only": True,
        "due_date": "2026-12-04",
        "due_at": None,
    }

    result = format_task_list({"tasks": [task], "total": 1})

    assert "Database Project" in result
    assert "Project" in result
    assert "high priority" in result
    assert "Dec 04, 2026" in result


def test_formats_task_without_deadline():
    task = {
        "title": "Database Revision",
        "category": "Other",
        "status": "in_progress",
        "priority": "medium",
        "due_date_only": False,
        "due_date": None,
        "due_at": None,
    }

    result = format_task_list({"tasks": [task], "total": 1})

    assert "Database Revision" in result
    assert "No deadline" in result


# The deadline separator is a single em dash (U+2014). The source file is
# valid UTF-8; writing the escape here keeps the assertion ASCII-safe and
# catches a mojibake copy being introduced later.
EM_DASH = "\u2014"


def test_deadline_separator_is_a_single_em_dash():
    task = {
        "title": "Database Project",
        "category": "Project",
        "status": "todo",
        "priority": "high",
        "due_date_only": True,
        "due_date": "2026-12-04",
        "due_at": None,
    }

    result = format_task_list({"tasks": [task], "total": 1})

    assert f" {EM_DASH} Due Dec 04, 2026" in result
    assert "â€" not in result


def test_no_deadline_separator_is_a_single_em_dash():
    task = {
        "title": "Database Revision",
        "category": "Other",
        "status": "in_progress",
        "priority": "medium",
        "due_date_only": False,
        "due_date": None,
        "due_at": None,
    }

    result = format_task_list({"tasks": [task], "total": 1})

    assert f" {EM_DASH} No deadline" in result
    assert "â€" not in result