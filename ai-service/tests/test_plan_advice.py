"""Sprint 3 planning advice: schema, MCP inputs, and the model's answer."""

import asyncio
import json
import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import config, main
from app.agents import plan_advice, task_extraction
from app.errors import (
    AI_UNAVAILABLE,
    MCP_UNAVAILABLE,
    MCPUnavailableError,
    OllamaUnavailableError,
)
from app.schemas.plan_advice import (
    FreeTimeSlotInput,
    PlanAdviceRequest,
    PlanTaskInput,
)


STUDENT_ID = "3f8c2a4e-9b1d-4c7e-8a2f-6d5b4c3a2e1f"
OTHER_STUDENT_ID = "9a7b6c5d-4e3f-4a2b-9c8d-7e6f5a4b3c2d"
INTERNAL_KEY = "test-internal-key-not-a-real-secret"

HEADERS = {
    "X-Internal-API-Key": INTERNAL_KEY,
    "X-Student-ID": STUDENT_ID,
    "X-Timezone": "Europe/Istanbul",
}

# One exam (due first, high), one project (due later, low, own estimate),
# and two tasks without a deadline that sort by title.
EXAM_ID = "11111111-1111-4111-8111-111111111111"
PROJECT_ID = "22222222-2222-4222-8222-222222222222"
QUIZ_ID = "33333333-3333-4333-8333-333333333333"
ASSIGNMENT_ID = "44444444-4444-4444-8444-444444444444"

BODY = {
    "student_id": STUDENT_ID,
    "start_date": "2026-12-01",
    "end_date": "2026-12-07",
    "daily_study_minutes": 120,
    "free_times": [
        {"day": "monday", "start_time": "09:00", "end_time": "11:00"}
    ],
    "tasks": [
        {
            "id": EXAM_ID,
            "title": "Networking Exam",
            "category": "exam",
            "priority": "high",
            "due_date": "2026-12-04",
            "due_date_only": True,
        },
        {
            "id": PROJECT_ID,
            "title": "Database Project",
            "category": "project",
            "priority": "low",
            "due_date": "2026-12-08",
            "estimated_minutes": 90,
        },
    ],
    "timezone": "Europe/Istanbul",
    "current_time_utc": "2026-11-25T09:00:00Z",
}


def _task(**overrides) -> PlanTaskInput:
    values = {
        "id": EXAM_ID,
        "title": "Networking Exam",
        "category": "exam",
        "priority": "high",
        "status": "todo",
    }
    values.update(overrides)
    return PlanTaskInput.model_validate(values)


def _request(**overrides) -> PlanAdviceRequest:
    values = {
        "student_id": STUDENT_ID,
        "start_date": "2026-12-01",
        "end_date": "2026-12-07",
        "daily_study_minutes": 120,
        "timezone": "Europe/Istanbul",
        "current_time_utc": "2026-11-25T09:00:00Z",
    }
    values.update(overrides)
    return PlanAdviceRequest.model_validate(values)


def _fake_ollama(monkeypatch, content, **options):
    captured = {}

    class FakeClient:
        def __init__(self, host, timeout=None):
            captured["timeout"] = timeout

        def chat(self, **kwargs):
            captured.update(kwargs)
            return SimpleNamespace(message=SimpleNamespace(content=content))

    monkeypatch.setattr(task_extraction, "Client", FakeClient)
    return captured


def _answer(**overrides) -> str:
    payload = {
        "summary": "Start with the exam.",
        "tasks": [
            {
                "task_id": EXAM_ID,
                "minutes": 240,
                "rationale": "High priority, so it comes first.",
            }
        ],
    }
    payload.update(overrides)
    return json.dumps(payload)


# --- request validation -----------------------------------------------------


def test_endpoint_rejects_a_missing_api_key(monkeypatch):
    monkeypatch.setattr(config, "INTERNAL_API_KEY", INTERNAL_KEY)

    response = TestClient(main.app).post(
        "/internal/v1/plan-advice",
        json=BODY,
        headers={"X-Student-ID": STUDENT_ID},
    )

    assert response.status_code == 401


def test_endpoint_rejects_a_student_mismatch(monkeypatch):
    """Same as the other internal endpoints: a mismatch is a 400."""

    monkeypatch.setattr(config, "INTERNAL_API_KEY", INTERNAL_KEY)

    response = TestClient(main.app).post(
        "/internal/v1/plan-advice",
        json=BODY,
        headers={**HEADERS, "X-Student-ID": OTHER_STUDENT_ID},
    )

    assert response.status_code == 400


def test_end_date_before_start_date_is_rejected(monkeypatch):
    monkeypatch.setattr(config, "INTERNAL_API_KEY", INTERNAL_KEY)

    response = TestClient(main.app).post(
        "/internal/v1/plan-advice",
        json={**BODY, "end_date": "2026-11-30"},
        headers=HEADERS,
    )

    assert response.status_code == 422


def test_invalid_student_id_is_rejected(monkeypatch):
    monkeypatch.setattr(config, "INTERNAL_API_KEY", INTERNAL_KEY)

    response = TestClient(main.app).post(
        "/internal/v1/plan-advice",
        json={**BODY, "student_id": "not-a-uuid"},
        headers=HEADERS,
    )

    assert response.status_code == 422


def test_invalid_timezone_is_rejected(monkeypatch):
    monkeypatch.setattr(config, "INTERNAL_API_KEY", INTERNAL_KEY)

    response = TestClient(main.app).post(
        "/internal/v1/plan-advice",
        json={**BODY, "timezone": "Not/AZone"},
        headers=HEADERS,
    )

    assert response.status_code == 422


@pytest.mark.parametrize("minutes", [14, 1441, 0, -10])
def test_daily_study_minutes_outside_the_range_is_rejected(
    monkeypatch, minutes
):
    monkeypatch.setattr(config, "INTERNAL_API_KEY", INTERNAL_KEY)

    response = TestClient(main.app).post(
        "/internal/v1/plan-advice",
        json={**BODY, "daily_study_minutes": minutes},
        headers=HEADERS,
    )

    assert response.status_code == 422


def test_unknown_request_fields_are_ignored(monkeypatch):
    """The contract is forward compatible: extra fields must not break it."""

    monkeypatch.setattr(config, "INTERNAL_API_KEY", INTERNAL_KEY)
    _fake_ollama(monkeypatch, _answer())

    response = TestClient(main.app).post(
        "/internal/v1/plan-advice",
        json={**BODY, "some_future_field": "ignored"},
        headers=HEADERS,
    )

    assert response.status_code == 200


# --- the model call ---------------------------------------------------------


def test_the_model_is_called_with_plain_json_and_a_bounded_timeout(
    monkeypatch,
):
    captured = _fake_ollama(monkeypatch, _answer())

    plan_advice.run_plan_advice_llm(
        _request(),
        free_times=[
            FreeTimeSlotInput(
                day="monday", start_time="09:00", end_time="11:00"
            )
        ],
        tasks=[_task()],
    )

    assert captured["model"] == config.OLLAMA_MODEL
    # A schema: without it qwen2.5:3b often stopped after one or two tasks.
    schema = captured["format"]
    items = schema["properties"]["tasks"]
    assert list(schema["properties"]) == ["tasks", "summary"]
    assert items["items"]["properties"]["task_id"]["enum"] == [EXAM_ID]
    assert items["minItems"] == items["maxItems"] == 1
    assert captured["options"]["temperature"] == 0.1
    # The token limit grows with the number of tasks.
    assert captured["options"]["num_predict"] == (
        plan_advice.ADVICE_BASE_TOKENS + plan_advice.ADVICE_TOKENS_PER_TASK
    )
    assert captured["timeout"] == config.PLAN_ADVICE_TIMEOUT_SECONDS

    system = captured["messages"][0]["content"]
    assert captured["messages"][0]["role"] == "system"
    assert "No Markdown" in system
    assert "cannot create, change, complete or delete tasks" in system
    # The period, the daily limit, the free times and the tasks all reach it.
    user = captured["messages"][-1]["content"]
    assert "2026-12-01" in user and "2026-12-07" in user
    assert "daily_study_minutes: 120" in user
    assert "monday: 09:00-11:00" in user
    assert EXAM_ID in user and "Networking Exam" in user
    # Minutes are the task's total, not one session.
    assert "total study time" in system
    assert "Due this Friday" not in system


def test_deadlines_reach_the_model_in_local_time_with_the_weekday(
    monkeypatch,
):
    captured = _fake_ollama(monkeypatch, _answer())

    plan_advice.run_plan_advice_llm(
        _request(),
        free_times=[],
        tasks=[
            _task(due_date_only=True, due_date="2026-12-03"),
            # 21:30 UTC is already Saturday in Istanbul (UTC+3).
            _task(id=PROJECT_ID, due_at="2026-12-04T21:30:00Z"),
            _task(id=QUIZ_ID),
        ],
    )

    user = captured["messages"][-1]["content"]
    assert "Thursday 2026-12-03 |" in user
    assert "Saturday 2026-12-05 00:30 |" in user
    assert "| no deadline |" in user


@pytest.mark.parametrize(
    "rationale",
    [
        "Due this Friday and high priority.",
        "Exam on Thursday.",
        "Due Dec 3.",
        "Due tomorrow.",
        "Needs 2 hours.",
        "Due next week, so start early.",
        "The deadline is at 23:59.",
    ],
)
def test_a_rationale_naming_a_date_is_dropped(monkeypatch, rationale):
    # The backend then shows its own deadline text in the student's zone.
    _fake_ollama(
        monkeypatch,
        _answer(
            tasks=[
                {"task_id": EXAM_ID, "minutes": 60, "rationale": rationale}
            ]
        ),
    )

    response = plan_advice.run_plan_advice_llm(
        _request(), free_times=[], tasks=[_task()]
    )

    assert response.tasks[0].rationale is None


@pytest.mark.parametrize(
    "rationale",
    [
        "High priority, so it comes first.",
        "A project takes longer, so start it early.",
        "Its deadline comes before the quiz's.",
        "Monitor your progress on the reading.",
    ],
)
def test_a_rationale_without_a_date_is_kept(monkeypatch, rationale):
    _fake_ollama(
        monkeypatch,
        _answer(
            tasks=[
                {"task_id": EXAM_ID, "minutes": 60, "rationale": rationale}
            ]
        ),
    )

    response = plan_advice.run_plan_advice_llm(
        _request(), free_times=[], tasks=[_task()]
    )

    assert response.tasks[0].rationale == rationale


@pytest.mark.parametrize(
    "summary",
    [None, "", "Start with the exam on Friday.", "Study 3 hours a day."],
)
def test_a_missing_or_dated_summary_falls_back_to_the_order(
    monkeypatch, summary
):
    _fake_ollama(
        monkeypatch,
        _answer(
            summary=summary,
            tasks=[
                {"task_id": PROJECT_ID, "minutes": 240},
                {"task_id": EXAM_ID, "minutes": 180},
            ],
        ),
    )

    response = plan_advice.run_plan_advice_llm(
        _request(),
        free_times=[],
        tasks=[
            _task(),
            _task(id=PROJECT_ID, title="Database Project"),
            _task(id=QUIZ_ID, title="Algorithms Quiz"),
        ],
    )

    # Only the tasks the model ordered are named, in its order.
    assert response.summary == (
        "Start with Database Project, then Networking Exam."
    )


def test_the_token_limit_is_capped(monkeypatch):
    first_id = str(uuid.UUID(int=1))
    captured = _fake_ollama(
        monkeypatch, _answer(tasks=[{"task_id": first_id, "minutes": 60}])
    )

    plan_advice.run_plan_advice_llm(
        _request(),
        free_times=[],
        tasks=[
            _task(id=str(uuid.UUID(int=index + 1)), title=f"Task {index}")
            for index in range(100)
        ],
    )

    assert captured["options"]["num_predict"] == plan_advice.ADVICE_MAX_TOKENS


@pytest.mark.parametrize(
    ("rationale", "priority", "kept"),
    [
        ("Highest priority exam.", "high", True),
        ("High priority, so it comes first.", "high", True),
        ("Low priority quiz.", "low", True),
        ("Highest priority and the exam comes first.", "low", False),
        ("Medium priority project.", "high", False),
        ("Lowest priority task.", "medium", False),
        ("Urgent priority.", "low", False),
        # Seen live: "Mid priority exam" for a high-priority midterm.
        ("Mid priority exam.", "high", False),
        ("Mid-priority quiz.", "medium", True),
        ("Middle priority task.", "low", False),
    ],
)
def test_a_rationale_must_name_its_own_priority(
    monkeypatch, rationale, priority, kept
):
    _fake_ollama(
        monkeypatch,
        _answer(
            tasks=[
                {"task_id": EXAM_ID, "minutes": 60, "rationale": rationale}
            ]
        ),
    )

    response = plan_advice.run_plan_advice_llm(
        _request(), free_times=[], tasks=[_task(priority=priority)]
    )

    assert (response.tasks[0].rationale == rationale) is kept


@pytest.mark.parametrize(
    ("rationale", "task_id", "kept"),
    [
        # The quiz is due first, the project last, the reading has none.
        ("The earliest deadline, so start here.", QUIZ_ID, True),
        ("The earliest deadline, so start here.", EXAM_ID, False),
        ("Has the closest deadline.", PROJECT_ID, False),
        ("The latest deadline, so it can wait.", PROJECT_ID, True),
        ("The farthest deadline.", QUIZ_ID, False),
        ("No deadline, so it comes last.", ASSIGNMENT_ID, True),
        ("No deadline, so it comes last.", EXAM_ID, False),
        ("Medium priority task due next.", ASSIGNMENT_ID, False),
        ("Due next, so start early.", EXAM_ID, True),
        ("The earliest deadline.", ASSIGNMENT_ID, False),
    ],
)
def test_a_rationale_must_compare_deadlines_correctly(
    monkeypatch, rationale, task_id, kept
):
    tasks = [
        _task(id=QUIZ_ID, title="Quiz", due_date="2026-12-02"),
        _task(id=EXAM_ID, title="Exam", due_date="2026-12-04"),
        _task(id=PROJECT_ID, title="Project", due_at="2026-12-06T10:00:00Z"),
        _task(id=ASSIGNMENT_ID, title="Reading"),
    ]
    _fake_ollama(
        monkeypatch,
        _answer(
            tasks=[
                {"task_id": task_id, "minutes": 60, "rationale": rationale}
            ]
        ),
    )

    response = plan_advice.run_plan_advice_llm(
        _request(), free_times=[], tasks=tasks
    )

    advice = {item.task_id: item.rationale for item in response.tasks}
    assert (advice[task_id] == rationale) is kept


def test_a_lower_case_rationale_is_capitalised(monkeypatch):
    _fake_ollama(
        monkeypatch,
        _answer(
            tasks=[
                {
                    "task_id": EXAM_ID,
                    "minutes": 60,
                    "rationale": "highest priority exam",
                }
            ]
        ),
    )

    response = plan_advice.run_plan_advice_llm(
        _request(), free_times=[], tasks=[_task()]
    )

    assert response.tasks[0].rationale == "Highest priority exam"


@pytest.mark.parametrize(
    "summary",
    [
        "Start with the exam, it has the highest priority.",
        "Begin with the task with the earliest deadline.",
        "The reading has no deadline, so it comes last.",
    ],
)
def test_a_summary_naming_priorities_or_deadlines_falls_back(
    monkeypatch, summary
):
    _fake_ollama(monkeypatch, _answer(summary=summary))

    response = plan_advice.run_plan_advice_llm(
        _request(), free_times=[], tasks=[_task()]
    )

    assert response.summary == "Start with Networking Exam."


def test_tasks_reach_the_model_in_deadline_order(monkeypatch):
    captured = _fake_ollama(
        monkeypatch, _answer(tasks=[{"task_id": QUIZ_ID, "minutes": 60}])
    )

    plan_advice.run_plan_advice_llm(
        _request(),
        free_times=[],
        tasks=[
            _task(id=ASSIGNMENT_ID, title="Reading"),
            _task(id=PROJECT_ID, title="Project", due_date="2026-12-06"),
            _task(id=QUIZ_ID, title="Quiz", due_date="2026-12-02"),
        ],
    )

    user = captured["messages"][-1]["content"]
    assert user.index(QUIZ_ID) < user.index(PROJECT_ID) < user.index(
        ASSIGNMENT_ID
    )


def test_the_fallback_summary_names_at_most_three_tasks():
    tasks = [
        _task(id=EXAM_ID, title="A"),
        _task(id=PROJECT_ID, title="B"),
        _task(id=QUIZ_ID, title="C"),
        _task(id=ASSIGNMENT_ID, title="D"),
    ]
    items = [
        plan_advice.TaskAdviceItem(task_id=task.id) for task in tasks
    ]

    assert plan_advice._fallback_summary(items, tasks) == (
        "Start with A, then B, then C, and 1 more."
    )
    assert plan_advice._fallback_summary(items[:1], tasks) == "Start with A."


def test_nothing_to_plan_short_circuits(monkeypatch):
    def unexpected_client_call(*args, **kwargs):
        raise AssertionError("Ollama must not be called without tasks")

    monkeypatch.setattr(
        task_extraction, "Client", unexpected_client_call
    )
    monkeypatch.setattr(config, "INTERNAL_API_KEY", INTERNAL_KEY)

    response = TestClient(main.app).post(
        "/internal/v1/plan-advice",
        json={**BODY, "tasks": []},
        headers=HEADERS,
    )

    assert response.status_code == 200
    assert response.json() == {
        "summary": plan_advice.NO_OPEN_TASKS_SUMMARY,
        "tasks": [],
    }


def test_only_done_tasks_are_not_planned():
    """A finished task is dropped before the model is asked for anything."""

    async def unexpected_call(**kwargs):
        raise AssertionError("MCP must not be called for a full request")

    free_times, tasks = asyncio.run(
        plan_advice.resolve_planning_inputs(
            _request(
                tasks=[_task(status="done")],
                free_times=[],
            ),
            STUDENT_ID,
        )
    )

    assert tasks == []
    # No free times given: the backend's default day.
    assert len(free_times) == len(plan_advice.WEEKDAYS)


# --- what the answer becomes ------------------------------------------------


def test_unknown_and_duplicate_task_ids_are_dropped(monkeypatch):
    _fake_ollama(
        monkeypatch,
        _answer(
            tasks=[
                {"task_id": EXAM_ID, "minutes": 240, "rationale": "First."},
                # Twice, and an id that is not in the request.
                {"task_id": EXAM_ID, "minutes": 30, "rationale": "Again."},
                {
                    "task_id": "99999999-9999-4999-8999-999999999999",
                    "minutes": 30,
                    "rationale": "Not a task of this request.",
                },
            ]
        ),
    )

    response = plan_advice.run_plan_advice_llm(
        _request(),
        free_times=[],
        tasks=[_task()],
    )

    assert [(item.task_id, item.minutes) for item in response.tasks] == [
        (EXAM_ID, 240)
    ]


def test_missing_tasks_are_appended_in_order(monkeypatch):
    _fake_ollama(monkeypatch, _answer())

    response = plan_advice.run_plan_advice_llm(
        _request(),
        free_times=[],
        tasks=[
            _task(),
            _task(
                id=PROJECT_ID,
                title="Database Project",
                category="project",
                priority="low",
                due_date="2026-12-08",
            ),
            _task(
                id=QUIZ_ID,
                title="Algorithms Quiz",
                category="quiz",
                priority="medium",
            ),
            _task(
                id=ASSIGNMENT_ID,
                title="Database Assignment",
                category="assignment",
                priority="medium",
            ),
        ],
    )

    assert [item.task_id for item in response.tasks] == [
        EXAM_ID,
        PROJECT_ID,
        QUIZ_ID,
        ASSIGNMENT_ID,
    ]
    # The exam is the only advised task; the rest have no rationale, so the
    # backend shows its own deadline text in the student's time zone.
    assert response.tasks[0].rationale == "High priority, so it comes first."
    assert [item.rationale for item in response.tasks[1:]] == [None] * 3
    # Only the model's own minutes; the rest are left to the backend's
    # fallback by priority.
    assert [item.minutes for item in response.tasks] == [240, None, None, None]


def test_the_students_own_estimate_wins(monkeypatch):
    _fake_ollama(
        monkeypatch,
        _answer(tasks=[{"task_id": EXAM_ID, "minutes": 30}]),
    )

    response = plan_advice.run_plan_advice_llm(
        _request(),
        free_times=[],
        tasks=[_task(estimated_minutes=45)],
    )

    assert response.tasks[0].minutes == 45


@pytest.mark.parametrize(
    ("advised", "expected"),
    [
        (5000, 1440),
        (1441, 1440),
        (240, 240),
        ("200", 200),
        (180, 180),
        # Below the backend's 180 for a high task: its fallback applies.
        (179, None),
        (15, None),
        (5, None),
        (0, None),
        # Unusable minutes are no answer: the backend's fallback applies.
        ("not a number", None),
        (None, None),
        (True, None),
        (float("nan"), None),
        (float("inf"), None),
        (float("-inf"), None),
    ],
)
def test_minutes_are_clamped_or_fall_back(monkeypatch, advised, expected):
    _fake_ollama(
        monkeypatch,
        _answer(tasks=[{"task_id": EXAM_ID, "minutes": advised}]),
    )

    response = plan_advice.run_plan_advice_llm(
        _request(),
        free_times=[],
        tasks=[_task()],
    )

    assert response.tasks[0].minutes == expected


@pytest.mark.parametrize(
    ("priority", "advised", "expected"),
    [
        ("high", 120, None),
        ("medium", 119, None),
        ("medium", 120, 120),
        ("low", 59, None),
        ("low", 60, 60),
        ("Low", 90, 90),
        # No fallback known for this priority: only the 15-1440 clamp.
        ("someday", 5, 15),
        ("someday", 45, 45),
    ],
)
def test_minutes_below_the_backends_fallback_are_dropped(
    monkeypatch, priority, advised, expected
):
    _fake_ollama(
        monkeypatch,
        _answer(tasks=[{"task_id": EXAM_ID, "minutes": advised}]),
    )

    response = plan_advice.run_plan_advice_llm(
        _request(),
        free_times=[],
        tasks=[_task(priority=priority)],
    )

    assert response.tasks[0].minutes == expected


def test_markdown_and_line_breaks_are_removed(monkeypatch):
    rationale = "**Exam** first:\n" + ("very " * 120).strip()
    _fake_ollama(
        monkeypatch,
        _answer(
            summary="## Plan\n- Start **early**",
            tasks=[
                {
                    "task_id": EXAM_ID,
                    "minutes": 60,
                    "rationale": rationale,
                }
            ],
        ),
    )

    response = plan_advice.run_plan_advice_llm(
        _request(),
        free_times=[],
        tasks=[_task()],
    )

    assert response.summary == "Plan\n- Start early"
    # One line, at most 300 characters, no Markdown left.
    assert "\n" not in response.tasks[0].rationale
    assert "**" not in response.tasks[0].rationale
    assert len(response.tasks[0].rationale) == 300


def test_a_long_summary_is_cut(monkeypatch):
    _fake_ollama(monkeypatch, _answer(summary="x" * 1500))

    response = plan_advice.run_plan_advice_llm(
        _request(),
        free_times=[],
        tasks=[_task()],
    )

    assert len(response.summary) == 1000


@pytest.mark.parametrize(
    "content",
    [
        "Sorry, I cannot do that.",
        json.dumps({"summary": "Start early.", "tasks": []}),
        json.dumps({"summary": "Start early."}),
        json.dumps(
            {"tasks": [{"task_id": OTHER_STUDENT_ID, "minutes": 60}]}
        ),
        json.dumps(["not", "an", "object"]),
    ],
)
def test_an_answer_without_usable_advice_is_no_advice(monkeypatch, content):
    # The backend then plans by itself and tells the student the AI
    # wasn't used, instead of showing our own order as the AI's.
    _fake_ollama(monkeypatch, content)

    with pytest.raises(OllamaUnavailableError):
        plan_advice.run_plan_advice_llm(
            _request(),
            free_times=[],
            tasks=[_task(priority="high"), _task(id=PROJECT_ID)],
        )


def test_an_unusable_answer_becomes_a_503(monkeypatch):
    monkeypatch.setattr(config, "INTERNAL_API_KEY", INTERNAL_KEY)
    _fake_ollama(monkeypatch, "Sorry, I cannot do that.")

    response = TestClient(main.app).post(
        "/internal/v1/plan-advice", json=BODY, headers=HEADERS
    )

    assert response.status_code == 503
    assert response.json() == {"detail": AI_UNAVAILABLE}


def test_no_daily_limit_is_accepted(monkeypatch):
    # The backend sends null when the student set no daily limit.
    monkeypatch.setattr(config, "INTERNAL_API_KEY", INTERNAL_KEY)
    captured = _fake_ollama(monkeypatch, _answer())

    response = TestClient(main.app).post(
        "/internal/v1/plan-advice",
        json={**BODY, "daily_study_minutes": None},
        headers=HEADERS,
    )

    assert response.status_code == 200
    assert response.json()["tasks"][0]["task_id"] == EXAM_ID
    user = captured["messages"][1]["content"]
    assert "daily_study_minutes: no limit" in user


def test_a_missing_daily_limit_is_accepted():
    body = {
        key: value
        for key, value in BODY.items()
        if key != "daily_study_minutes"
    }

    assert PlanAdviceRequest.model_validate(body).daily_study_minutes is None


def test_a_timed_deadline_sorts_before_a_date_only_one_on_the_same_day(
    monkeypatch,
):
    # The model advises only on the quiz; the other two are appended.
    _fake_ollama(
        monkeypatch,
        _answer(tasks=[{"task_id": QUIZ_ID, "minutes": 30}]),
    )

    response = plan_advice.run_plan_advice_llm(
        _request(),
        free_times=[],
        tasks=[
            _task(id=QUIZ_ID, title="Algorithms Quiz", category="quiz"),
            _task(id=EXAM_ID, due_date_only=True, due_date="2026-12-04"),
            _task(
                id=PROJECT_ID,
                due_date_only=False,
                due_date=None,
                due_at="2026-12-04T08:00:00Z",
            ),
        ],
    )

    assert [item.task_id for item in response.tasks] == [
        QUIZ_ID,
        PROJECT_ID,
        EXAM_ID,
    ]


# --- inputs from MCP --------------------------------------------------------


def test_inputs_are_fetched_when_the_request_has_none(monkeypatch):
    async def fake_list_student_tasks(**kwargs):
        return {
            "tasks": [
                {
                    "id": EXAM_ID,
                    "title": "Networking Exam",
                    "category": "exam",
                    "priority": "high",
                    "status": "todo",
                    "due_date": "2026-12-04",
                },
                {
                    "id": PROJECT_ID,
                    "title": "Database Project",
                    "status": "done",
                    "category": "project",
                },
            ],
            "total": 2,
        }

    async def fake_availability(**kwargs):
        return {
            "slots": [
                {
                    "day": "tuesday",
                    "start_time": "10:00",
                    "end_time": "12:00",
                }
            ],
            "uses_default": False,
            "default_day": {"start_time": "09:00", "end_time": "21:00"},
        }

    monkeypatch.setattr(
        plan_advice, "list_student_tasks", fake_list_student_tasks
    )
    monkeypatch.setattr(
        plan_advice, "get_student_availability", fake_availability
    )

    free_times, tasks = asyncio.run(
        plan_advice.resolve_planning_inputs(
            _request(tasks=None, free_times=None),
            STUDENT_ID,
        )
    )

    # Only the student's identity goes to MCP, never a model's guess.
    assert [slot.day for slot in free_times] == ["tuesday"]
    assert [task.id for task in tasks] == [EXAM_ID]


def test_the_default_day_is_expanded_across_the_week(monkeypatch):
    async def fake_list_student_tasks(**kwargs):
        return {"tasks": [_task().model_dump()], "total": 1}

    async def fake_availability(**kwargs):
        return {
            "slots": [],
            "uses_default": True,
            "default_day": {"start_time": "09:00", "end_time": "21:00"},
        }

    monkeypatch.setattr(
        plan_advice, "list_student_tasks", fake_list_student_tasks
    )
    monkeypatch.setattr(
        plan_advice, "get_student_availability", fake_availability
    )

    free_times, tasks = asyncio.run(
        plan_advice.resolve_planning_inputs(
            _request(tasks=None, free_times=None),
            STUDENT_ID,
        )
    )

    assert [slot.day for slot in free_times] == list(
        plan_advice.WEEKDAYS
    )
    assert all(
        slot.start_time == "09:00" and slot.end_time == "21:00"
        for slot in free_times
    )
    assert [task.id for task in tasks] == [EXAM_ID]


def test_the_requests_own_lists_win(monkeypatch):
    async def unexpected_call(**kwargs):
        raise AssertionError("MCP must not be called for a full request")

    monkeypatch.setattr(
        plan_advice, "list_student_tasks", unexpected_call
    )
    monkeypatch.setattr(
        plan_advice, "get_student_availability", unexpected_call
    )

    free_times, tasks = asyncio.run(
        plan_advice.resolve_planning_inputs(
            _request(
                tasks=[_task()],
                free_times=[
                    FreeTimeSlotInput(
                        day="friday", start_time="14:00", end_time="16:00"
                    )
                ],
            ),
            STUDENT_ID,
        )
    )

    assert [slot.day for slot in free_times] == ["friday"]
    assert [task.id for task in tasks] == [EXAM_ID]


def test_empty_free_times_mean_the_default_day(monkeypatch):
    # The backend sends [] when the student set none; its planner then uses
    # 09:00-21:00 every day, so the model is told the same.
    async def unexpected_call(**kwargs):
        raise AssertionError("MCP must not be called for a full request")

    monkeypatch.setattr(
        plan_advice, "list_student_tasks", unexpected_call
    )
    monkeypatch.setattr(
        plan_advice, "get_student_availability", unexpected_call
    )

    free_times, _ = asyncio.run(
        plan_advice.resolve_planning_inputs(
            _request(tasks=[_task()], free_times=[]),
            STUDENT_ID,
        )
    )

    assert [slot.day for slot in free_times] == list(plan_advice.WEEKDAYS)
    assert all(
        (slot.start_time, slot.end_time) == ("09:00", "21:00")
        for slot in free_times
    )


# --- upstream failures ------------------------------------------------------


def test_ollama_failure_becomes_a_503(monkeypatch):
    class DownClient:
        def __init__(self, host, timeout=None):
            pass

        def chat(self, **kwargs):
            raise ConnectionError("refused")

    monkeypatch.setattr(task_extraction, "Client", DownClient)
    monkeypatch.setattr(config, "INTERNAL_API_KEY", INTERNAL_KEY)

    response = TestClient(main.app).post(
        "/internal/v1/plan-advice",
        json=BODY,
        headers=HEADERS,
    )

    assert response.status_code == 503
    assert response.json() == {"detail": AI_UNAVAILABLE}


def test_mcp_failure_becomes_a_503(monkeypatch):
    async def failing_list_student_tasks(**kwargs):
        raise MCPUnavailableError()

    monkeypatch.setattr(
        plan_advice, "list_student_tasks", failing_list_student_tasks
    )
    monkeypatch.setattr(config, "INTERNAL_API_KEY", INTERNAL_KEY)

    response = TestClient(main.app).post(
        "/internal/v1/plan-advice",
        json={**BODY, "tasks": None, "free_times": None},
        headers=HEADERS,
    )

    assert response.status_code == 503
    assert response.json() == {"detail": MCP_UNAVAILABLE}


# --- the live model ---------------------------------------------------------


@pytest.mark.ollama
def test_live_model_advises_on_open_tasks():
    """qwen2.5:3b must answer the JSON the backend's parser expects."""

    request = _request()
    tasks = [
        _task(due_date="2026-12-04", due_date_only=True, priority="high"),
        _task(
            id=PROJECT_ID,
            title="Database Project",
            category="project",
            priority="medium",
            due_at="2026-12-08T23:59:00Z",
            due_date_only=False,
        ),
    ]

    response = plan_advice.run_plan_advice_llm(
        request,
        free_times=[
            FreeTimeSlotInput(
                day="monday", start_time="09:00", end_time="11:00"
            )
        ],
        tasks=tasks,
    )

    # Every open task got advice exactly once, and only ids that exist.
    # The order is the model's; the backend checks it against deadlines.
    assert sorted(item.task_id for item in response.tasks) == [
        EXAM_ID,
        PROJECT_ID,
    ]
    assert all(
        item.minutes is None or 15 <= item.minutes <= 1440
        for item in response.tasks
    )
    # Always a summary (the model's or the order in words), never Markdown.
    assert response.summary
    assert "**" not in response.summary