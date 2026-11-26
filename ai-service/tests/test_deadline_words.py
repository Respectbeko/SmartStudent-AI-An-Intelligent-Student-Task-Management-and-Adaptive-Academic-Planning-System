import json
from datetime import date, time
from types import SimpleNamespace

import pytest

from app.agents import task_extraction
from app.agents.deadline_words import (
    appears_in,
    resolve_date,
    resolve_time,
    split_date_and_time,
)

THURSDAY = date(2026, 11, 26)


@pytest.mark.parametrize(
    ("words", "expected"),
    [
        ("today", date(2026, 11, 26)),
        ("tonight", date(2026, 11, 26)),
        ("tomorrow", date(2026, 11, 27)),
        ("the day after tomorrow", date(2026, 11, 28)),
        ("Friday", date(2026, 11, 27)),
        ("on Friday", date(2026, 11, 27)),
        ("by Fri", date(2026, 11, 27)),
        ("this Friday", date(2026, 11, 27)),
        ("next Friday", date(2026, 12, 4)),  # the Friday of next week
        ("next Monday", date(2026, 11, 30)),
        ("this Monday", date(2026, 11, 30)),
        ("Thursday", date(2026, 11, 26)),  # today's weekday: today
        ("next Thursday", date(2026, 12, 3)),
        ("in 3 days", date(2026, 11, 29)),
        ("3 days", date(2026, 11, 29)),
        ("within two weeks", date(2026, 12, 10)),
        ("in a week", date(2026, 12, 3)),
        ("December 5", date(2026, 12, 5)),
        ("Dec 5th", date(2026, 12, 5)),
        ("5 December", date(2026, 12, 5)),
        ("the 5th of December", date(2026, 12, 5)),
        ("January 10", date(2027, 1, 10)),  # next occurrence
        ("November 20", date(2027, 11, 20)),  # already past this year
        ("December 5, 2027", date(2027, 12, 5)),
        ("2026-12-05", date(2026, 12, 5)),
    ],
)
def test_dates(words, expected):
    assert resolve_date(words, THURSDAY) == expected


@pytest.mark.parametrize(
    "words",
    ["next week", "this weekend", "soon", "February 30", "end of the month", "", None],
)
def test_unreadable_dates_are_none(words):
    assert resolve_date(words, THURSDAY) is None


@pytest.mark.parametrize(
    ("words", "expected"),
    [
        ("14:00", time(14, 0)),
        ("9:30", time(9, 30)),
        ("at 23:00", time(23, 0)),
        ("2pm", time(14, 0)),
        ("2:30 pm", time(14, 30)),
        ("12am", time(0, 0)),
        ("12 pm", time(12, 0)),
        ("noon", time(12, 0)),
    ],
)
def test_times(words, expected):
    assert resolve_time(words) == expected


@pytest.mark.parametrize("words", ["5", "at 5", "25:00", "13pm", "evening", None])
def test_unreadable_times_are_none(words):
    # A bare "5" could be morning or evening: not guessed.
    assert resolve_time(words) is None


@pytest.mark.parametrize(
    ("words", "expected"),
    [
        ("Friday 14:00", ("Friday", "14:00")),
        ("tomorrow at noon", ("tomorrow", "noon")),
        ("December 5 at 11pm", ("December 5", "11pm")),
        ("December 5", ("December 5", None)),
        ("in 3 days", ("in 3 days", None)),
    ],
)
def test_split_date_and_time(words, expected):
    assert split_date_and_time(words) == expected


def test_appears_in_ignores_case_and_spacing():
    assert appears_in("next  Friday", "My exam is NEXT friday!")
    assert not appears_in("December 5", "My exam is next Friday")
    assert not appears_in("", "anything")


# --- The word-based answer format, end to end through the parser -------------


def _extract(monkeypatch, message, proposal, tz="Europe/Istanbul",
             now="2026-11-26T09:00:00Z"):
    answer = {"proposals": [{"title": "Physics Exam", **proposal}], "warnings": []}

    class FakeClient:
        def __init__(self, host, timeout=None):
            pass

        def chat(self, **kwargs):
            return SimpleNamespace(message=SimpleNamespace(content=json.dumps(answer)))

    monkeypatch.setattr(task_extraction, "Client", FakeClient)
    return task_extraction.extract_task_proposals(message, tz, now)


def test_words_become_a_date_only_deadline(monkeypatch):
    result = _extract(
        monkeypatch, "I have a physics exam next Friday",
        {"deadline_words": "next Friday", "time_words": None},
    )

    (proposal,) = result.proposals
    assert (proposal.due_date, proposal.due_at, proposal.due_date_only) == (
        "2026-12-04", None, True,
    )
    assert result.warnings == []


def test_words_with_a_time_become_an_exact_local_deadline(monkeypatch):
    result = _extract(
        monkeypatch, "physics exam December 5 at 23:00",
        {"deadline_words": "December 5", "time_words": "23:00"},
    )

    (proposal,) = result.proposals
    assert proposal.due_at == "2026-12-05T23:00:00+03:00"
    assert proposal.due_date is None and proposal.due_date_only is False


def test_time_inside_the_deadline_words_is_used(monkeypatch):
    result = _extract(
        monkeypatch, "physics exam by Friday 14:00",
        {"deadline_words": "Friday 14:00", "time_words": None},
    )

    assert result.proposals[0].due_at == "2026-11-27T14:00:00+03:00"


def test_time_without_a_date_is_today(monkeypatch):
    result = _extract(
        monkeypatch, "submit the physics exam form by 5pm",
        {"deadline_words": None, "time_words": "5pm"},
    )

    assert result.proposals[0].due_at == "2026-11-26T17:00:00+03:00"


def test_tomorrow_is_counted_in_the_students_time_zone(monkeypatch):
    # 23:30 on Thursday in New York is already Friday in UTC.
    result = _extract(
        monkeypatch, "physics exam tomorrow",
        {"deadline_words": "tomorrow"},
        tz="America/New_York", now="2026-11-27T04:30:00Z",
    )

    assert result.proposals[0].due_date == "2026-11-27"


def test_offset_follows_daylight_saving_time(monkeypatch):
    # Berlin is UTC+1 in winter and UTC+2 from the last Sunday of March.
    result = _extract(
        monkeypatch, "physics exam April 2 at 10:00",
        {"deadline_words": "April 2", "time_words": "10:00"},
        tz="Europe/Berlin",
    )

    assert result.proposals[0].due_at == "2027-04-02T10:00:00+02:00"


def test_invented_deadline_is_not_used(monkeypatch):
    result = _extract(
        monkeypatch, "I need to prepare for my physics exam",
        {"deadline_words": "December 5", "time_words": None},
    )

    (proposal,) = result.proposals
    assert (proposal.due_date, proposal.due_at) == (None, None)
    assert result.warnings == [
        "The deadline of “Physics Exam” couldn't be read, so it has none. Please add it."
    ]


def test_invented_time_is_dropped_silently(monkeypatch):
    result = _extract(
        monkeypatch, "physics exam tomorrow",
        {"deadline_words": "tomorrow", "time_words": "08:00"},
    )

    (proposal,) = result.proposals
    assert (proposal.due_date, proposal.due_at) == ("2026-11-27", None)
    assert result.warnings == []


def test_unreadable_words_keep_the_task_with_a_warning(monkeypatch):
    result = _extract(
        monkeypatch, "physics exam sometime next week",
        {"deadline_words": "sometime next week"},
    )

    (proposal,) = result.proposals
    assert (proposal.due_date, proposal.due_at) == (None, None)
    assert "couldn't be read" in result.warnings[0]


def test_unreadable_time_keeps_the_date_with_a_warning(monkeypatch):
    result = _extract(
        monkeypatch, "physics exam tomorrow at 5",
        {"deadline_words": "tomorrow", "time_words": "at 5"},
    )

    (proposal,) = result.proposals
    assert (proposal.due_date, proposal.due_at) == ("2026-11-27", None)
    assert result.warnings == [
        "The time of “Physics Exam”'s deadline couldn't be read, so it's due "
        "at the end of the day. Please check it."
    ]


def test_extraction_prompt_has_no_calendar_but_chat_context_does():
    extraction = task_extraction._build_time_context(
        "Europe/Istanbul", "2026-11-26T09:00:00Z", calendar=False
    )
    chat = task_extraction._build_time_context(
        "Europe/Istanbul", "2026-11-26T09:00:00Z"
    )

    assert "CALENDAR" not in extraction and "Today is Thursday." in extraction
    assert "- Friday 2026-11-27 (tomorrow)" in chat
    # "next Friday" in a chat answer means the same day as in a task.
    assert "- Friday 2026-12-04 (next week)" in chat
    assert "- Sunday 2026-11-29\n" in chat


@pytest.mark.parametrize(
    ("day", "message", "expected"),
    [
        ("tomorrow", "Math quiz tomorrow at noon", "noon"),
        ("Friday", "lab report by Friday 14:00!", "14:00"),
        ("December 5", "essay due December 5, by 11pm", "11pm"),
        ("Monday", "exam on Monday and a quiz at 2pm", None),  # not right after
        ("Monday", "exam on Monday 5", None),  # not a clear time
    ],
)
def test_time_right_after_the_day(day, message, expected):
    from app.agents.deadline_words import time_after

    assert time_after(day, message) == expected


def test_time_the_model_left_out_is_found_in_the_message(monkeypatch):
    result = _extract(
        monkeypatch, "Physics exam tomorrow at noon",
        {"deadline_words": "tomorrow", "time_words": None},
    )

    assert result.proposals[0].due_at == "2026-11-27T12:00:00+03:00"
