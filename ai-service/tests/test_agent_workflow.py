"""The chat's agent workflow: Task Agent → Planning Agent handoff (Sprint 3)."""

import pytest
from fastapi.testclient import TestClient

from app import config, main
from app.agents import chat_orchestrator, plan_advice, workflow
from app.agents.chat_orchestrator import detect_chat_intents
from app.errors import MCPUnavailableError, OllamaUnavailableError
from app.schemas.plan_advice import PlanAdviceResponse, TaskAdviceItem
from app.schemas.proposal import ProposalResponse, TaskProposal


STUDENT_ID = "3f8c2a4e-9b1d-4c7e-8a2f-6d5b4c3a2e1f"
INTERNAL_KEY = "test-internal-key-not-a-real-secret"

HEADERS = {
    "X-Internal-API-Key": INTERNAL_KEY,
    "X-Student-ID": STUDENT_ID,
    "X-Timezone": "Europe/Istanbul",
}

BODY = {
    "student_id": STUDENT_ID,
    "conversation_id": "0b1c2d3e-4f5a-6b7c-8d9e-0f1a2b3c4d5e",
    "history": [],
    "document_ids": None,
    "timezone": "Europe/Istanbul",
    # 23:30 UTC is already Thursday 2026-11-26 in Istanbul.
    "current_time_utc": "2026-11-25T23:30:00Z",
}

EXAM_ID = "11111111-1111-4111-8111-111111111111"
LAB_ID = "22222222-2222-4222-8222-222222222222"
READING_ID = "33333333-3333-4333-8333-333333333333"
DONE_ID = "44444444-4444-4444-8444-444444444444"

TASKS = [
    {
        "id": READING_ID,
        "title": "Read chapter seven",
        "category": "reading",
        "priority": "low",
        "status": "todo",
        "estimated_minutes": 45,
    },
    {
        "id": EXAM_ID,
        "title": "Networking Exam",
        "category": "exam",
        "priority": "high",
        "status": "todo",
        "due_at": "2026-12-04T08:00:00Z",
    },
    {
        "id": DONE_ID,
        "title": "Finished essay",
        "category": "essay",
        "priority": "medium",
        "status": "done",
        "due_date": "2026-11-20",
        "due_date_only": True,
    },
    {
        "id": LAB_ID,
        "title": "Physics Lab Report",
        "category": "lab",
        "priority": "medium",
        "status": "in_progress",
        "due_date": "2026-12-02",
        "due_date_only": True,
    },
]

AVAILABILITY = {
    "slots": [{"day": "monday", "start_time": "10:00", "end_time": "12:00"}],
    "uses_default": False,
    "default_day": {"start_time": "09:00", "end_time": "21:00"},
}


def _advice(**kwargs) -> PlanAdviceResponse:
    return PlanAdviceResponse(
        summary="Start with the lab report, then the exam.",
        tasks=[
            TaskAdviceItem(
                task_id=LAB_ID,
                minutes=120,
                rationale="Its deadline comes first",
            ),
            TaskAdviceItem(task_id=EXAM_ID, minutes=None, rationale=None),
            TaskAdviceItem(task_id=READING_ID, minutes=45, rationale=None),
        ],
    )


@pytest.fixture
def agents(monkeypatch):
    """Fake upstreams; records what each agent was asked."""

    seen = {"advise": [], "extract": 0, "reply": 0, "list": 0, "free": 0}
    tasks = {"value": TASKS}
    advice = {"value": _advice}

    async def fake_list_student_tasks(**kwargs):
        seen["list"] += 1
        assert kwargs["student_id"] == STUDENT_ID
        return {"tasks": tasks["value"], "total": len(tasks["value"])}

    async def fake_availability(**kwargs):
        seen["free"] += 1
        assert kwargs["student_id"] == STUDENT_ID
        return AVAILABILITY

    def fake_advise(**kwargs):
        seen["advise"].append(kwargs)
        return advice["value"](**kwargs)

    def fake_extract(**kwargs):
        seen["extract"] += 1
        return ProposalResponse(
            proposals=[
                TaskProposal(
                    title="Algorithms Quiz",
                    category="Quiz",
                    priority="medium",
                    due_date="2026-11-27",
                    due_date_only=True,
                )
            ]
        )

    def fake_reply(**kwargs):
        seen["reply"] += 1
        return "A generated answer."

    monkeypatch.setattr(
        plan_advice, "list_student_tasks", fake_list_student_tasks
    )
    monkeypatch.setattr(
        plan_advice, "get_student_availability", fake_availability
    )
    monkeypatch.setattr(
        chat_orchestrator, "list_student_tasks", fake_list_student_tasks
    )
    monkeypatch.setattr(main, "run_plan_advice_llm", fake_advise)
    monkeypatch.setattr(main, "extract_task_proposals", fake_extract)
    monkeypatch.setattr(main, "generate_chat_reply", fake_reply)
    monkeypatch.setattr(config, "INTERNAL_API_KEY", INTERNAL_KEY)

    seen["tasks"] = tasks
    seen["advice"] = advice
    return seen


def _post(message: str):
    client = TestClient(main.app)
    return client.post(
        "/internal/v1/chat",
        headers=HEADERS,
        json={**BODY, "message": message},
    )


# --- routing ------------------------------------------------------------------


@pytest.mark.parametrize(
    "message",
    [
        "Help me plan my week",
        "Can you make me a study plan?",
        "Plan my study time please",
        "what should I work on first?",
        "Which task should I do first?",
        "Please prioritize my tasks",
        "Organize my revision for the finals",
        "Where should I start?",
    ],
)
def test_planning_requests_are_detected(message):
    intents = detect_chat_intents(message)

    assert intents.plan_study
    assert not intents.extract_tasks


@pytest.mark.parametrize(
    "message",
    [
        "I need to plan my presentation due Friday",
        "I have a physics exam next week",
        "What is a good way to plan an essay?",
        "Show my tasks",
        "Hello!",
    ],
)
def test_other_messages_are_no_planning_request(message):
    assert not detect_chat_intents(message).plan_study


def test_planning_still_extracts_a_task_named_in_another_clause():
    intents = detect_chat_intents(
        "Help me plan my week, I have a quiz on Friday"
    )

    assert intents.plan_study
    assert intents.extract_tasks


# --- the handoff ----------------------------------------------------------------


def test_task_agent_hands_the_open_tasks_to_the_planning_agent(agents):
    response = _post("Help me plan my week")

    assert response.status_code == 200
    assert agents["list"] == 1
    assert agents["free"] == 1
    assert agents["reply"] == 0
    assert agents["extract"] == 0

    (call,) = agents["advise"]
    # The open tasks only, in deadline order (no deadline last).
    assert [task.id for task in call["tasks"]] == [LAB_ID, EXAM_ID, READING_ID]
    request = call["request"]
    # The coming week from the student's local today, with no daily limit.
    assert request.start_date.isoformat() == "2026-11-26"
    assert request.end_date.isoformat() == "2026-12-02"
    assert request.daily_study_minutes is None
    assert request.student_id == STUDENT_ID
    # Free times read over MCP by the Planning Agent.
    assert [(slot.day, slot.start_time) for slot in call["free_times"]] == [
        ("monday", "10:00")
    ]
    assert call["timeout"] <= config.PLAN_ADVICE_TIMEOUT_SECONDS

    body = response.json()
    assert body["proposals"] == []
    assert body["content"] == "\n".join(
        [
            workflow.PLAN_INTRO,
            "1. Physics Lab Report (due Dec 02, 2026, about 2 h of study): "
            "Its deadline comes first.",
            # Due 08:00 UTC is 11:00 in Istanbul.
            "2. Networking Exam (due Dec 04, 2026 11:00)",
            "3. Read chapter seven (no deadline, about 45 min of study)",
            "Start with the lab report, then the exam.",
            workflow.PLAN_OUTRO,
        ]
    )


def test_the_workflow_steps_are_recorded_in_order(agents, monkeypatch):
    states = []
    real = workflow.run_chat_workflow

    async def spy(state, **kwargs):
        states.append(state)
        return await real(state, **kwargs)

    monkeypatch.setattr(main, "run_chat_workflow", spy)

    _post("Help me plan my week, I have a quiz on Friday")

    (state,) = states
    assert [(step.agent, step.action) for step in state.steps] == [
        ("task_agent", "extract"),
        ("task_agent", "collect_open_tasks"),
        ("planning_agent", "advise"),
    ]
    assert "handed to planning_agent" in state.steps[1].outcome


def test_a_new_task_in_the_same_message_is_proposed_not_planned(agents):
    body = _post("Help me plan my week, I have a quiz on Friday").json()

    assert [proposal["title"] for proposal in body["proposals"]] == [
        "Algorithms Quiz"
    ]
    assert "I identified 1 potential academic task(s)" in body["content"]
    assert workflow.NEW_TASKS_NOT_PLANNED in body["content"]
    # The unsaved quiz has no id, so it is not in the advice.
    (call,) = agents["advise"]
    assert len(call["tasks"]) == 3


def test_nothing_to_plan_does_not_call_the_model(agents):
    agents["tasks"]["value"] = [TASKS[2]]  # only a done task

    body = _post("Help me plan my week").json()

    assert agents["advise"] == []
    assert agents["free"] == 0
    assert body["content"] == workflow.NOTHING_TO_PLAN


def test_without_the_model_the_tasks_come_in_deadline_order(agents):
    def down(**kwargs):
        raise OllamaUnavailableError()

    agents["advice"]["value"] = down

    response = _post("What should I work on first?")

    assert response.status_code == 200
    content = response.json()["content"]
    assert content.startswith(workflow.PLAN_FALLBACK_INTRO)
    assert content.index("Physics Lab Report") < content.index(
        "Networking Exam"
    ) < content.index("Read chapter seven")
    assert workflow.PLAN_INTRO not in content


def test_without_time_left_the_model_is_not_called(agents, monkeypatch):
    monkeypatch.setattr(config, "CHAT_TIME_BUDGET_SECONDS", 1.0)
    monkeypatch.setattr(config, "CHAT_REPLY_MIN_SECONDS", 15.0)

    content = _post("Help me plan my week").json()["content"]

    assert agents["advise"] == []
    assert content.startswith(workflow.PLAN_FALLBACK_INTRO)


def test_an_mcp_failure_is_a_503(agents, monkeypatch):
    async def failing(**kwargs):
        raise MCPUnavailableError()

    monkeypatch.setattr(plan_advice, "get_student_availability", failing)

    response = _post("Help me plan my week")

    assert response.status_code == 503
    assert agents["advise"] == []


def test_a_long_task_list_is_cut_and_says_so(agents):
    agents["tasks"]["value"] = [
        {
            "id": f"{n:08d}-0000-4000-8000-000000000000",
            "title": f"Task {n}",
            "category": "assignment",
            "priority": "medium",
            "status": "todo",
            "due_date": f"2026-12-{n:02d}",
            "due_date_only": True,
        }
        for n in range(1, 21)
    ]
    agents["advice"]["value"] = lambda **kwargs: PlanAdviceResponse(
        tasks=[
            TaskAdviceItem(task_id=task.id) for task in kwargs["tasks"]
        ]
    )

    content = _post("Help me plan my week").json()["content"]

    (call,) = agents["advise"]
    assert len(call["tasks"]) == workflow.PLAN_TASKS_MAX
    assert call["tasks"][0].title == "Task 1"
    assert (
        f"Only your first {workflow.PLAN_TASKS_MAX} unfinished tasks"
        in content
    )


def test_advice_for_a_task_not_handed_on_is_not_shown(agents):
    agents["advice"]["value"] = lambda **kwargs: PlanAdviceResponse(
        tasks=[
            TaskAdviceItem(task_id=DONE_ID, rationale="Not an open task"),
            TaskAdviceItem(task_id=EXAM_ID),
        ]
    )

    content = _post("Help me plan my week").json()["content"]

    assert "Finished essay" not in content
    assert "1. Networking Exam" in content


def test_a_task_list_and_a_plan_in_one_message(agents):
    content = _post("Show my tasks and help me plan my week").json()["content"]

    assert content.startswith("You have 4 task(s):")
    assert workflow.PLAN_INTRO in content


def test_other_messages_keep_the_generated_reply(agents):
    body = _post("How do I take good lecture notes?").json()

    assert agents["reply"] == 1
    assert agents["advise"] == []
    assert body["content"] == "A generated answer."
