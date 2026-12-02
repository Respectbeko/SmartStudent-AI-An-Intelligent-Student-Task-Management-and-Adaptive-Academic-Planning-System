
import json
from types import SimpleNamespace

import pytest

from app.agents import task_extraction


def test_extract_task_proposals(monkeypatch):
    fake_response = {
        "proposals": [
            {
                "title": "Database Project",
                "description": None,
                "course": "Database Systems",
                "category": "Project",
                "priority": "high",
                "due_date": "2026-12-04",
                "due_date_only": True,
                "due_at": None,
                "evidence": "Database project by December 4",
                "source_document_id": None,
            }
        ],
        "warnings": [],
    }

    class FakeClient:
        def __init__(self, host, timeout=None):
            self.host = host
            self.timeout = timeout

        def chat(self, **kwargs):
            return SimpleNamespace(
                message=SimpleNamespace(
                    content=json.dumps(fake_response)
                )
            )

    monkeypatch.setattr(task_extraction, "Client", FakeClient)

    result = task_extraction.extract_task_proposals(
        student_text="I have a Database Systems project due December 4. It is high priority.",
        timezone_name="Europe/Istanbul",
        current_time_utc="2026-11-25T09:00:00Z",
    )

    assert len(result.proposals) == 1
    assert result.proposals[0].title == "Database Project"
    assert result.proposals[0].category == "Project"
    assert result.proposals[0].priority == "high"
    assert result.proposals[0].due_date == "2026-12-04"
    assert result.proposals[0].due_date_only is True
    assert result.proposals[0].evidence is None
    assert result.warnings == []

    print("\n--- TEST 1: SUCCESSFUL TASK EXTRACTION ---")
    print(result.proposals[0].model_dump_json(indent=4))
    print("Warnings:", result.warnings)


def test_extract_task_proposal_without_deadline(monkeypatch):
    fake_response = {
        "proposals": [
            {
                "title": "Database Exam Preparation",
                "description": None,
                "course": "Database Systems",
                "category": "Exam",
                "priority": "medium",
                "due_date": None,
                "due_date_only": False,
                "due_at": None,
                "evidence": "I need to prepare for my Database Systems exam",
                "source_document_id": None,
            }
        ],
        "warnings": [],
    }

    class FakeClient:
        def __init__(self, host, timeout=None):
            self.host = host
            self.timeout = timeout

        def chat(self, **kwargs):
            return SimpleNamespace(
                message=SimpleNamespace(
                    content=json.dumps(fake_response)
                )
            )

    monkeypatch.setattr(task_extraction, "Client", FakeClient)

    result = task_extraction.extract_task_proposals(
        student_text="I need to prepare for my Database Systems exam.",
        timezone_name="Europe/Istanbul",
        current_time_utc="2026-11-25T09:00:00Z",
    )

    assert len(result.proposals) == 1

    proposal = result.proposals[0]

    assert proposal.title == "Database Exam Preparation"
    assert proposal.category == "Exam"
    assert proposal.due_date is None
    assert proposal.due_date_only is False
    assert proposal.due_at is None
    assert result.warnings == []

    print("\n--- TEST 2: TASK WITHOUT DEADLINE ---")
    print(proposal.model_dump_json(indent=4))
    print("Warnings:", result.warnings)


def test_extract_task_proposals_empty_message(monkeypatch):
    def unexpected_client_call(*args, **kwargs):
        raise AssertionError(
            "Ollama should not be called for an empty message."
        )

    monkeypatch.setattr(
        task_extraction,
        "Client",
        unexpected_client_call,
    )

    result = task_extraction.extract_task_proposals(
        student_text="",
        timezone_name="Europe/Istanbul",
        current_time_utc="2026-11-25T09:00:00Z",
    )

    assert result.proposals == []
    assert result.warnings == []

    print("\n--- TEST 3: EMPTY MESSAGE ---")
    print("Proposals:", result.proposals)
    print("Warnings:", result.warnings)
    print("Ollama called: No")


def test_extract_task_proposals_invalid_response(monkeypatch):
    fake_response = {
        "proposals": [
            {
                "title": "Database Project",
                "category": "Homework",
                "priority": "high",
            }
        ],
        "warnings": [],
    }

    class FakeClient:
        def __init__(self, host, timeout=None):
            self.host = host
            self.timeout = timeout

        def chat(self, **kwargs):
            return SimpleNamespace(
                message=SimpleNamespace(
                    content=json.dumps(fake_response)
                )
            )

    monkeypatch.setattr(task_extraction, "Client", FakeClient)

    result = task_extraction.extract_task_proposals(
        student_text="I have a Database Project. It is high priority.",
        timezone_name="Europe/Istanbul",
        current_time_utc="2026-11-25T09:00:00Z",
    )

    # An unknown category is not a reason to lose the task: it becomes null
    # and the backend uses its default ("other").
    assert len(result.proposals) == 1
    assert result.proposals[0].title == "Database Project"
    assert result.proposals[0].category is None
    assert result.proposals[0].priority == "high"
    assert result.warnings == []

    print("\n--- TEST 4: UNKNOWN CATEGORY ---")
    print("Proposals:", result.proposals)
    print("Warnings:", result.warnings)


def test_build_time_context_istanbul_timezone():
    result = task_extraction._build_time_context(
        timezone_name="Europe/Istanbul",
        current_time_utc="2026-11-25T09:00:00Z",
    )

    assert "2026-11-25T09:00:00+00:00" in result
    assert "Europe/Istanbul" in result
    assert "2026-11-25T12:00:00+03:00" in result

    print("\n--- TEST 5: TIMEZONE CONVERSION ---")
    print(result)


def _fake_ollama(monkeypatch, response):
    class FakeClient:
        def __init__(self, host, timeout=None):
            pass

        def chat(self, **kwargs):
            return SimpleNamespace(
                message=SimpleNamespace(content=json.dumps(response))
            )

    monkeypatch.setattr(task_extraction, "Client", FakeClient)


def _extract():
    return task_extraction.extract_task_proposals(
        student_text="I have some tasks.",
        timezone_name="Europe/Istanbul",
        current_time_utc="2026-11-25T09:00:00Z",
    )


def test_the_models_own_warnings_are_not_shown(monkeypatch):
    captured = {}

    class FakeClient:
        def __init__(self, host, timeout=None):
            pass

        def chat(self, **kwargs):
            captured.update(kwargs)
            return SimpleNamespace(
                message=SimpleNamespace(
                    content=json.dumps(
                        {
                            "proposals": [
                                {"title": "Chemistry Quiz", "category": "Quiz"},
                                {"title": "Lab Report", "due_date": "December 5"},
                            ],
                            # Seen live next to a correct quiz proposal.
                            "warnings": [
                                "The other tasks are not specified in the "
                                "message, so their details are not provided."
                            ],
                        }
                    )
                )
            )

    monkeypatch.setattr(task_extraction, "Client", FakeClient)

    result = _extract()

    assert [p.title for p in result.proposals] == [
        "Chemistry Quiz",
        "Lab Report",
    ]
    # Only the warning made in code is left.
    assert result.warnings == [
        "The deadline of “Lab Report” couldn't be read, "
        "so it has none. Please add it."
    ]
    # The model isn't asked for warnings at all.
    assert "warnings" not in captured["format"]["properties"]
    assert "warning" not in captured["messages"][0]["content"].casefold()


def test_one_unreadable_proposal_keeps_the_others(monkeypatch):
    _fake_ollama(
        monkeypatch,
        {
            "proposals": [
                {"title": "Physics Exam", "due_date": "2026-12-04"},
                {"title": "   "},
                {"title": ["not", "text"]},
                "not an object",
            ],
            "warnings": [],
        },
    )

    result = _extract()

    assert [p.title for p in result.proposals] == ["Physics Exam"]
    assert result.warnings == [
        "3 suggested tasks couldn't be read and were left out."
    ]


@pytest.mark.parametrize(
    ("deadline", "expected"),
    [
        # A date or a time in the other field is moved.
        ({"due_at": "2026-12-04"}, ("2026-12-04", None, True)),
        (
            {"due_date": "2026-12-04T10:00:00+03:00"},
            (None, "2026-12-04T10:00:00+03:00", False),
        ),
        ({"due_at": "2026-12-04T07:00:00Z"}, (None, "2026-12-04T07:00:00Z", False)),
    ],
)
def test_misplaced_deadline_is_moved(monkeypatch, deadline, expected):
    _fake_ollama(
        monkeypatch,
        {"proposals": [{"title": "Physics Exam", **deadline}], "warnings": []},
    )

    result = _extract()

    (proposal,) = result.proposals
    assert (proposal.due_date, proposal.due_at, proposal.due_date_only) == expected
    assert result.warnings == []


@pytest.mark.parametrize(
    "deadline",
    [
        {"due_at": "2026-12-05T10:00:00"},  # no offset: never guessed
        {"due_date": "December 5"},
        {"due_date": "2026-02-30"},
        {"due_at": 20261205},
    ],
)
def test_unreadable_deadline_keeps_the_task_without_one(monkeypatch, deadline):
    _fake_ollama(
        monkeypatch,
        {"proposals": [{"title": "Lab Report", **deadline}], "warnings": []},
    )

    result = _extract()

    (proposal,) = result.proposals
    assert proposal.title == "Lab Report"
    assert (proposal.due_date, proposal.due_at, proposal.due_date_only) == (
        None, None, False,
    )
    assert result.warnings == [
        "The deadline of “Lab Report” couldn't be read, "
        "so it has none. Please add it."
    ]


def test_enum_spellings_are_normalised(monkeypatch):
    _fake_ollama(
        monkeypatch,
        {
            "proposals": [
                {"title": "OS Exam", "category": "exam", "priority": "High"},
                {"title": "Essay", "category": "ASSIGNMENT", "priority": "urgent"},
            ],
            "warnings": [],
        },
    )

    result = _extract()

    # Categories are normalised; the priority comes only from the student's
    # words ("I have some tasks." says nothing), never from the model.
    assert [(p.category, p.priority) for p in result.proposals] == [
        ("Exam", "medium"),
        ("Assignment", "medium"),
    ]
    assert result.warnings == []


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("I have a physics exam, also the history essay is not urgent",
         {"Physics Exam": "medium", "History Essay": "low"}),
        ("Database project due Friday. It is high priority.",
         {"Physics Exam": "medium", "Database Project": "high"}),
        ("My OS exam is urgent but the history essay can wait",
         {"OS Exam": "high", "History Essay": "low"}),
        ("I have an exam tomorrow and an assignment due next week.",
         {"Exam": "medium", "Assignment": "medium"}),
    ],
)
def test_priority_comes_from_the_students_words(message, expected):
    for title, priority in expected.items():
        category = "Exam" if "Exam" in title else None
        assert task_extraction.explicit_priority(title, category, message) == priority


def test_model_cannot_invent_a_priority(monkeypatch):
    _fake_ollama(
        monkeypatch,
        {"proposals": [{"title": "Physics Exam", "priority": "high"}], "warnings": []},
    )

    result = task_extraction.extract_task_proposals(
        student_text="I have a physics exam on Monday.",
        timezone_name="Europe/Istanbul",
        current_time_utc="2026-11-26T09:00:00Z",
    )

    assert result.proposals[0].priority == "medium"


def test_date_wins_when_both_deadline_fields_are_sent(monkeypatch):
    _fake_ollama(
        monkeypatch,
        {
            "proposals": [
                {
                    "title": "DB Report",
                    "due_date": "2026-12-05",
                    "due_at": "2026-12-05T23:59:00+03:00",
                    "due_date_only": False,
                },
                {"title": "Quiz", "due_date": "", "due_at": ""},
            ],
            "warnings": [],
        },
    )

    report, quiz = _extract().proposals

    assert (report.due_date, report.due_at, report.due_date_only) == (
        "2026-12-05", None, True,
    )
    assert (quiz.due_date, quiz.due_at, quiz.due_date_only) == (
        None, None, False,
    )


def test_answer_that_is_not_an_object_gives_one_warning(monkeypatch):
    _fake_ollama(monkeypatch, ["not", "an", "object"])

    result = _extract()

    assert result.proposals == []
    assert result.warnings == [task_extraction.UNREADABLE_RESPONSE_WARNING]


# --- follow-ups that point at one earlier task -----------------------------


HISTORY_TEXT = (
    "I have a Linear Algebra midterm and an Operating Systems presentation."
)

FOLLOW_UP_TEXT = (
    "The second one is due next Monday at 10:30 and it's very important."
)

# What the model answers when it re-lists both tasks from the earlier turn
# instead of only the one the follow-up points at.
ORDINAL_BOTH_TASKS = {
    "proposals": [
        {
            "title": "Linear Algebra Midterm",
            "category": "Exam",
            "deadline_words": None,
            "time_words": None,
        },
        {
            "title": "Operating Systems Presentation",
            "category": "Presentation",
            "deadline_words": "next Monday",
            "time_words": "10:30",
        },
    ],
    "warnings": [],
}


def test_ordinal_followup_keeps_only_the_referenced_task(monkeypatch):
    _fake_ollama(monkeypatch, ORDINAL_BOTH_TASKS)

    result = task_extraction.extract_task_proposals(
        student_text=FOLLOW_UP_TEXT,
        timezone_name="Europe/Istanbul",
        current_time_utc="2026-11-25T09:00:00Z",
    )

    # The follow-up names one task, so only that one is proposed.
    assert [p.title for p in result.proposals] == [
        "Operating Systems Presentation"
    ]

    proposal = result.proposals[0]

    # The message's own words set the priority, not the model's.
    assert proposal.priority == "high"
    # "next Monday at 10:30" in the student's time zone, as a real instant.
    assert proposal.due_at == "2026-11-30T10:30:00+03:00"
    assert proposal.due_date is None
    assert proposal.due_date_only is False
    assert result.warnings == []


def test_ordinal_followup_low_priority(monkeypatch):
    _fake_ollama(monkeypatch, ORDINAL_BOTH_TASKS)

    result = task_extraction.extract_task_proposals(
        student_text="The second one is not urgent.",
        timezone_name="Europe/Istanbul",
        current_time_utc="2026-11-25T09:00:00Z",
    )

    (proposal,) = result.proposals

    assert proposal.title == "Operating Systems Presentation"
    assert proposal.priority == "low"
    assert (proposal.due_date, proposal.due_at) == (None, None)


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("It is not urgent", "low"),
        ("That one is very important", "high"),
        ("It's low priority", "low"),
        ("This one is critical", "high"),
    ],
)
def test_referential_priority_without_a_task_noun(message, expected):
    assert task_extraction.explicit_priority(
        "Operating Systems Presentation",
        "Presentation",
        message,
        single_followup=True,
    ) == expected
    # Without knowing it is the only task, "it" names nothing.
    assert task_extraction.explicit_priority(
        "Operating Systems Presentation", "Presentation", message
    ) == "medium"


def test_a_referential_message_with_a_task_noun_keeps_the_old_behaviour():
    """A message that names a task itself is read clause by clause, so the
    follow-up shortcut must not fire."""

    # "exam" is a task noun, so "it is urgent" is a clause of its own and
    # the ordinary matching still decides.
    assert task_extraction.explicit_priority(
        "Physics Exam", "Exam", "My physics exam is tomorrow, and it is urgent"
    ) == "high"
    assert task_extraction.explicit_priority(
        "Physics Exam", "Exam", "I have a physics exam and it is urgent"
    ) == "high"


def test_undated_multiple_tasks_are_both_extracted(monkeypatch):
    """A listed task needs no deadline to be one: both are extracted."""

    captured = {}

    class FakeClient:
        def __init__(self, host, timeout=None):
            pass

        def chat(self, **kwargs):
            captured.update(kwargs)
            return SimpleNamespace(
                message=SimpleNamespace(
                    content=json.dumps(
                        {
                            "proposals": [
                                {
                                    "title": "Linear Algebra Midterm",
                                    "category": "Exam",
                                },
                                {
                                    "title": "Operating Systems Presentation",
                                    "category": "Presentation",
                                },
                            ],
                            "warnings": [],
                        }
                    )
                )
            )

    monkeypatch.setattr(task_extraction, "Client", FakeClient)

    result = task_extraction.extract_task_proposals(
        student_text=HISTORY_TEXT,
        timezone_name="Europe/Istanbul",
        current_time_utc="2026-11-25T09:00:00Z",
    )

    assert [p.title for p in result.proposals] == [
        "Linear Algebra Midterm",
        "Operating Systems Presentation",
    ]
    # Neither task got a deadline, and neither was dropped for lacking one.
    assert all(
        p.due_date is None and p.due_at is None
        for p in result.proposals
    )
    assert result.warnings == []

    # The prompt says a listed task needs no deadline.
    system = captured["messages"][0]["content"]
    assert "Linear Algebra midterm" in system
    assert "and an Operating Systems presentation" in system


def test_the_prompt_asks_for_only_the_referenced_task(monkeypatch):
    captured = {}

    class FakeClient:
        def __init__(self, host, timeout=None):
            pass

        def chat(self, **kwargs):
            captured.update(kwargs)
            return SimpleNamespace(
                message=SimpleNamespace(content="{}")
            )

    monkeypatch.setattr(task_extraction, "Client", FakeClient)

    task_extraction.extract_task_proposals(
        student_text=FOLLOW_UP_TEXT,
        timezone_name="Europe/Istanbul",
        current_time_utc="2026-11-25T09:00:00Z",
        history=[
            {"role": "user", "content": HISTORY_TEXT},
            {"role": "assistant", "content": "I identified 2 tasks."},
        ],
    )

    system = captured["messages"][0]["content"]

    assert "the second one" in system
    assert "ONLY that one task" in system
    assert "Never re-extract the other tasks" in system
    # The earlier turn is in the messages, the current one last.
    roles = [message["role"] for message in captured["messages"][1:]]
    assert roles == ["user", "assistant", "user"]


def _parse(answer, message):
    return task_extraction.parse_proposal_response(
        json.dumps(answer),
        timezone_name="Europe/Istanbul",
        student_text=message,
        current_time_utc="2026-11-25T09:00:00Z",
    )


def test_an_ordinal_past_the_end_keeps_every_task():
    """"The third one" with two tasks can't be matched; no crash."""

    result = _parse(ORDINAL_BOTH_TASKS, "The third one is due Friday.")

    assert [p.title for p in result.proposals] == [
        "Linear Algebra Midterm",
        "Operating Systems Presentation",
    ]


def test_an_unreadable_task_does_not_shift_the_ordinal():
    answer = {
        "proposals": [
            {"title": "", "category": "Exam"},
            {"title": "Operating Systems Presentation",
             "category": "Presentation"},
            {"title": "Networks Lab Report", "category": "Lab"},
        ]
    }

    result = _parse(answer, "The second one is urgent.")

    assert [p.title for p in result.proposals] == [
        "Operating Systems Presentation"
    ]
    assert result.proposals[0].priority == "high"
    # The unreadable first item isn't the one asked about.
    assert result.warnings == []


def test_the_ordinal_on_an_unreadable_task_says_so():
    answer = {
        "proposals": [
            {"title": "Linear Algebra Midterm", "category": "Exam"},
            {"title": "", "category": "Presentation"},
        ]
    }

    result = _parse(answer, "The second one is urgent.")

    assert result.proposals == []
    assert result.warnings == [
        "1 suggested task couldn't be read and was left out."
    ]


@pytest.mark.parametrize(
    "message", ["That one is very important.", "It's urgent."]
)
def test_a_pronoun_followup_does_not_raise_every_listed_task(message):
    """The model re-listed both tasks; "it" can't say which one is meant,
    so neither is made high priority."""

    result = _parse(ORDINAL_BOTH_TASKS, message)

    assert [p.priority for p in result.proposals] == ["medium", "medium"]


def test_a_pronoun_followup_sets_the_priority_of_a_lone_task():
    answer = {"proposals": [ORDINAL_BOTH_TASKS["proposals"][1]]}

    result = _parse(answer, "That one is very important.")

    (proposal,) = result.proposals
    assert proposal.priority == "high"


@pytest.mark.parametrize(
    "message",
    [
        "My history essay isn't urgent",
        "My history essay isn’t urgent",
        "My history essay is not very important",
        "My history essay is not that urgent",
        "My history essay aren't urgent",
        "My history essay, no rush",
    ],
)
def test_negated_urgency_is_low(message):
    assert task_extraction.explicit_priority(
        "History Essay", "Essay", message
    ) == "low"


def test_the_final_one_is_an_ordinal_not_a_final_exam():
    result = _parse(ORDINAL_BOTH_TASKS, "The final one is urgent.")

    (proposal,) = result.proposals
    assert proposal.title == "Operating Systems Presentation"
    assert proposal.priority == "high"


def test_a_final_exam_is_still_a_task_noun():
    # "final" as a deliverable: not a follow-up, both tasks kept.
    result = _parse(ORDINAL_BOTH_TASKS, "I have a final, the second one too")

    assert len(result.proposals) == 2


def test_no_deadline_warning_for_a_task_the_ordinal_dropped():
    answer = {
        "proposals": [
            {"title": "Linear Algebra Midterm", "category": "Exam",
             "deadline_words": "sometime soon"},
            ORDINAL_BOTH_TASKS["proposals"][1],
        ]
    }

    result = _parse(
        answer, "The second one is due next Monday at 10:30 sometime soon."
    )

    assert [p.title for p in result.proposals] == [
        "Operating Systems Presentation"
    ]
    assert result.warnings == []


# --- a task the model left out is asked about once more --------------------


MIXED_TEXT = (
    "Hey! Going to the gym at 5, also I urgently need to finish my Database "
    "Systems project by next Wednesday, and I have a History quiz that is "
    "not urgent."
)


def _scripted_ollama(monkeypatch, *answers):
    """A fake model that gives `answers` in turn and records each call."""

    calls = []
    queue = list(answers)

    class FakeClient:
        def __init__(self, host, timeout=None):
            pass

        def chat(self, **kwargs):
            calls.append(kwargs)
            return SimpleNamespace(
                message=SimpleNamespace(content=json.dumps(queue.pop(0)))
            )

    monkeypatch.setattr(task_extraction, "Client", FakeClient)
    return calls


def _extract_message(text, history=None):
    return task_extraction.extract_task_proposals(
        student_text=text,
        timezone_name="Europe/Istanbul",
        current_time_utc="2026-12-02T09:00:00Z",
        history=history,
    )


PROJECT_ONLY = {
    "proposals": [
        {
            "title": "Database Systems project",
            "category": "Project",
            "deadline_words": "next Wednesday",
        }
    ]
}


def test_an_undated_task_left_out_is_asked_about_again(monkeypatch):
    """qwen2.5:3b proposed only the dated project; the quiz is recovered."""

    calls = _scripted_ollama(
        monkeypatch,
        PROJECT_ONLY,
        {"proposals": [{"title": "History quiz", "category": "Quiz"}]},
    )

    result = _extract_message(
        MIXED_TEXT,
        history=[{"role": "user", "content": "I have a Physics exam."}],
    )

    project, quiz = result.proposals
    assert (project.title, project.priority, project.due_date) == (
        "Database Systems project", "high", "2026-12-09"
    )
    # Priority and deadline still come from the whole message.
    assert (quiz.title, quiz.priority, quiz.due_date, quiz.due_at) == (
        "History quiz", "low", None, None
    )
    assert result.warnings == []

    # The second call has only the missed part, and no history.
    assert len(calls) == 2
    second = calls[1]["messages"]
    assert [m["role"] for m in second] == ["system", "user"]
    assert second[1]["content"] == "I have a History quiz that is not urgent."


def test_the_second_answer_adds_only_the_missed_task(monkeypatch):
    _scripted_ollama(
        monkeypatch,
        PROJECT_ONLY,
        {
            "proposals": [
                # Already proposed, and one the missed part doesn't name.
                {"title": "Database Systems project", "category": "Project"},
                {"title": "Gym session", "category": "Other"},
                {"title": "History quiz", "category": "Quiz"},
            ]
        },
    )

    result = _extract_message(MIXED_TEXT)

    assert [p.title for p in result.proposals] == [
        "Database Systems project",
        "History quiz",
    ]


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        # Every task is covered.
        (
            "I need to finish my Database Systems project by next Wednesday.",
            PROJECT_ONLY,
        ),
        # "the exam" is the exam already proposed.
        (
            "I have an Algorithms exam, the exam is very important.",
            {"proposals": [{"title": "Algorithms exam", "category": "Exam"}]},
        ),
        # No proposal at all: a question about an exam isn't a task.
        ("How should I study for an exam?", {"proposals": []}),
        # A follow-up that names no task.
        (
            "The second one is due Friday.",
            {"proposals": [{"title": "Physics report", "category": "Other"}]},
        ),
    ],
)
def test_no_second_call_when_nothing_was_missed(monkeypatch, text, answer):
    calls = _scripted_ollama(monkeypatch, answer)

    _extract_message(text)

    assert len(calls) == 1


def test_a_second_answer_with_nothing_new_changes_nothing(monkeypatch):
    calls = _scripted_ollama(monkeypatch, PROJECT_ONLY, {"proposals": []})

    result = _extract_message(MIXED_TEXT)

    assert len(calls) == 2
    assert [p.title for p in result.proposals] == ["Database Systems project"]
    assert result.warnings == []


# --- clauses: "the exam", whose deadline it is, a deadline the model missed -


def _parse_message(text, *proposals):
    return task_extraction.parse_proposal_response(
        json.dumps({"proposals": list(proposals)}),
        timezone_name="Europe/Istanbul",
        student_text=text,
        current_time_utc="2026-12-02T09:00:00Z",  # a Wednesday
    )


def _summary(result):
    return [
        (p.title, p.priority, p.due_date or p.due_at)
        for p in result.proposals
    ]


def test_the_exam_means_the_only_exam():
    result = _parse_message(
        "I have an Algorithms exam and a Networks lab report due Monday, "
        "the exam is very important.",
        {"title": "Algorithms exam", "category": "Exam"},
        {"title": "Networks lab report", "category": "Other",
         "deadline_words": "Monday"},
    )

    assert _summary(result) == [
        ("Algorithms exam", "high", None),
        ("Networks lab report", "medium", "2026-12-07"),
    ]


def test_the_quiz_is_ambiguous_with_two_quizzes():
    result = _parse_message(
        "I have a Math quiz and a History quiz, the quiz is urgent.",
        {"title": "Math quiz", "category": "Quiz"},
        {"title": "History quiz", "category": "Quiz"},
    )

    assert [p.priority for p in result.proposals] == ["medium", "medium"]


def test_a_final_project_is_not_the_final_exam():
    result = _parse_message(
        "My Final Project for Databases is due December 20, and the final "
        "exam is urgent.",
        {"title": "Final Project for Databases", "category": "Project",
         "deadline_words": "December 20"},
        {"title": "Final Exam", "category": "Exam",
         "deadline_words": "December 20"},
    )

    assert _summary(result) == [
        ("Final Project for Databases", "medium", "2026-12-20"),
        ("Final Exam", "high", None),
    ]


def test_another_tasks_deadline_is_dropped():
    result = _parse_message(
        "I have a Genetics exam, and the Robotics project is due on "
        "December 18.",
        {"title": "Genetics exam", "category": "Exam",
         "deadline_words": "December 18"},
        {"title": "Robotics project", "category": "Project",
         "deadline_words": "December 18"},
    )

    assert _summary(result) == [
        ("Genetics exam", "medium", None),
        ("Robotics project", "medium", "2026-12-18"),
    ]
    assert result.warnings == []


@pytest.mark.parametrize(
    "text",
    [
        "My History essay and Math quiz are both due Friday.",
        "My History essay and Math quiz, they are due Friday.",
    ],
)
def test_a_shared_deadline_is_kept(text):
    result = _parse_message(
        text,
        {"title": "History essay", "deadline_words": "Friday"},
        {"title": "Math quiz", "deadline_words": "Friday"},
    )

    assert [p.due_date for p in result.proposals] == [
        "2026-12-04", "2026-12-04"
    ]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Need to prepare a Marketing presentation for next Tuesday.",
         "2026-12-08"),
        ("My Marketing presentation is due on 20 December.", "2026-12-20"),
        ("The Marketing presentation is tomorrow.", "2026-12-03"),
    ],
)
def test_a_deadline_the_model_missed_is_read_from_the_tasks_clause(
    text, expected
):
    result = _parse_message(
        text, {"title": "Marketing presentation", "category": "Presentation"}
    )

    assert result.proposals[0].due_date == expected


def test_a_missed_deadline_keeps_its_time():
    result = _parse_message(
        "My Marketing presentation is due on December 20 at 14:00.",
        {"title": "Marketing presentation"},
    )

    assert result.proposals[0].due_at == "2026-12-20T14:00:00+03:00"


@pytest.mark.parametrize(
    "text",
    [
        # A start date, a duration, a weekday abbreviation that is a word,
        # and a day in another task's clause.
        "I'll start my Marketing presentation tomorrow.",
        "I'm working on the Marketing presentation on Monday.",
        "I need to practise the Marketing presentation for 3 days.",
        "Marketing presentation, sun is out",
        "I have a Marketing presentation, and my Law essay is due Friday.",
    ],
)
def test_no_deadline_is_read_where_there_is_none(text):
    result = _parse_message(text, {"title": "Marketing presentation"})

    assert result.proposals[0].due_date is None
    assert result.proposals[0].due_at is None


def test_documents_are_not_read_clause_by_clause():
    """Document extraction (qa.py) leaves `check_clauses` off."""

    zone = task_extraction.ZoneInfo("UTC")
    normalised = task_extraction._normalise_proposal(
        {"title": "Marketing presentation", "deadline_words": None},
        zone,
        task_extraction.date(2026, 12, 2),
        student_text="Marketing presentation for next Tuesday.",
    )

    assert normalised["due_date"] is None
