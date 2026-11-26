"""Study plans and jobs (contract "Study plans" v0.5, "Jobs" v0.4)."""

import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.models import Job, JobStatus, StudyPlan
from app.study_planning import SUMMARY_DEFAULT_ORDER, SUMMARY_WITHOUT_AI
from tests.conftest import TEST_INTERNAL_KEY, FakeAIService

PLANS = "/api/v1/study-plans"
JOBS = "/api/v1/jobs"
TASKS = "/api/v1/tasks"

# Sunday 2026-11-29, 21:00 in Istanbul (UTC+3, the test headers' zone).
NOW = datetime(2026, 11, 29, 18, 0, tzinfo=timezone.utc)
PLAN_FIELDS = {"id", "status", "created_at", "start_date", "end_date", "summary", "sessions", "unscheduled"}
JOB_FIELDS = {"id", "type", "status", "result_id", "error_message", "created_at", "updated_at"}


class Clock:
    def __init__(self) -> None:
        self.now = NOW

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def clock(api: TestClient) -> Clock:
    fixed = Clock()
    api.app.state.clock = fixed  # type: ignore[attr-defined]
    return fixed


def add_task(api: TestClient, headers: dict[str, str], **fields: Any) -> dict[str, Any]:
    response = api.post(TASKS, json={"title": "Essay", **fields}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def generate(api: TestClient, headers: dict[str, str], **fields: Any) -> Any:
    body = {"start_date": "2026-11-30", "end_date": "2026-12-06", "daily_study_minutes": None, "task_ids": None}
    return api.post(f"{PLANS}/generate", json={**body, **fields}, headers=headers)


def make_plan(api: TestClient, headers: dict[str, str], **fields: Any) -> dict[str, Any]:
    """Generates a plan and returns it (the job runs right after the 202)."""
    response = generate(api, headers, **fields)
    assert response.status_code == 202, response.text
    job = api.get(f"{JOBS}/{response.json()['id']}", headers=headers).json()
    assert job["status"] == "succeeded", job
    plan = api.get(f"{PLANS}/{job['result_id']}", headers=headers)
    assert plan.status_code == 200, plan.text
    return plan.json()


def detail(response: Any) -> str:
    body = response.json()["detail"]
    return body if isinstance(body, str) else " ".join(error["msg"] for error in body)


# --- generate and jobs --------------------------------------------------------------


def test_generate_answers_202_with_a_job_and_the_job_gives_a_proposed_plan(
    api: TestClient, ada: dict[str, str], clock: Clock
) -> None:
    task = add_task(api, ada, title="Lab report", estimated_minutes=120)

    response = generate(api, ada)

    assert response.status_code == 202
    job = response.json()
    assert set(job) == JOB_FIELDS
    assert job["type"] == "study_plan_generation"
    assert job["status"] == "queued" and job["result_id"] is None and job["error_message"] is None
    assert job["created_at"] == "2026-11-29T18:00:00Z"

    finished = api.get(f"{JOBS}/{job['id']}", headers=ada).json()
    assert finished["status"] == "succeeded"
    plan = api.get(f"{PLANS}/{finished['result_id']}", headers=ada).json()
    assert set(plan) == PLAN_FIELDS
    assert plan["status"] == "proposed"
    assert (plan["start_date"], plan["end_date"]) == ("2026-11-30", "2026-12-06")
    # The fake AI service gives no usable advice, so the backend planned alone.
    assert plan["summary"] == SUMMARY_WITHOUT_AI
    assert plan["unscheduled"] == []
    # Monday 09:00–10:30 and 10:45–11:15 in Istanbul (default day, no free times).
    assert [(s["start_at"], s["end_at"]) for s in plan["sessions"]] == [
        ("2026-11-30T06:00:00Z", "2026-11-30T07:30:00Z"),
        ("2026-11-30T07:45:00Z", "2026-11-30T08:15:00Z"),
    ]
    session = plan["sessions"][0]
    assert set(session) == {"id", "task_id", "title", "start_at", "end_at", "rationale"}
    assert session["task_id"] == task["id"] and session["title"] == "Lab report"
    assert session["rationale"] == "No deadline."


def test_sessions_use_the_free_times_and_the_daily_limit(api: TestClient, ada: dict[str, str], clock: Clock) -> None:
    add_task(api, ada, estimated_minutes=600)
    slots = [{"day": "tuesday", "start_time": "18:00", "end_time": "22:00"}]
    assert api.put("/api/v1/availability", json={"slots": slots}, headers=ada).status_code == 200

    plan = make_plan(api, ada, daily_study_minutes=120)

    # Tuesdays only (one in the period), at most 2 h: 18:00–19:30, 19:45–20:15.
    assert [(s["start_at"], s["end_at"]) for s in plan["sessions"]] == [
        ("2026-12-01T15:00:00Z", "2026-12-01T16:30:00Z"),
        ("2026-12-01T16:45:00Z", "2026-12-01T17:15:00Z"),
    ]
    (left,) = plan["unscheduled"]
    assert left["reason"] == "Needs about 10 h, but only 2 h fit in this period."


def test_only_the_chosen_tasks_are_planned(api: TestClient, ada: dict[str, str], clock: Clock) -> None:
    chosen = add_task(api, ada, title="Chosen", estimated_minutes=30)
    add_task(api, ada, title="Other", estimated_minutes=30)

    plan = make_plan(api, ada, task_ids=[chosen["id"], chosen["id"]])

    assert [s["title"] for s in plan["sessions"]] == ["Chosen"]


def test_the_ai_is_asked_for_advice_with_the_tasks_period_and_free_times(
    api: TestClient, ada: dict[str, str], fake_ai: FakeAIService, clock: Clock
) -> None:
    task = add_task(api, ada, title="Problem set", course="MATH 201", category="assignment", priority="high",
                    due_at="2026-12-02T14:00:00Z", estimated_minutes=90)
    add_task(api, ada, title="Already done").get("id")
    done = add_task(api, ada, title="Done task")
    api.patch(f"{TASKS}/{done['id']}", json={"status": "done"}, headers=ada)
    slots = [{"day": "monday", "start_time": "09:00", "end_time": "12:00"}]
    api.put("/api/v1/availability", json={"slots": slots}, headers=ada)

    make_plan(api, ada, daily_study_minutes=180)

    request = fake_ai.requests[-1]
    assert str(request.url) == "http://ai.test/internal/v1/plan-advice"
    assert request.headers["X-Internal-API-Key"] == TEST_INTERNAL_KEY
    assert request.headers["X-Timezone"] == "Europe/Istanbul"
    body = fake_ai.last_body
    assert body["student_id"] == request.headers["X-Student-ID"]
    assert body["timezone"] == "Europe/Istanbul"
    assert (body["start_date"], body["end_date"], body["daily_study_minutes"]) == ("2026-11-30", "2026-12-06", 180)
    assert body["free_times"] == slots
    sent = {t["title"]: t for t in body["tasks"]}
    assert set(sent) == {"Problem set", "Already done"}  # open tasks only
    assert sent["Problem set"] == {
        "id": task["id"], "title": "Problem set", "course": "MATH 201", "category": "assignment",
        "priority": "high", "status": "todo", "due_at": "2026-12-02T14:00:00Z", "due_date_only": False,
        "due_date": None, "estimated_minutes": 90,
    }


def test_the_ais_advice_shapes_the_plan(api: TestClient, ada: dict[str, str], fake_ai: FakeAIService, clock: Clock) -> None:
    # Neither has a deadline, so the default order would take the older task first.
    # Without their own estimates, so the AI's minutes count.
    first = add_task(api, ada, title="Older task")
    pick = add_task(api, ada, title="AI's pick")
    fake_ai.answer = {
        "summary": "Starts with the reading, which is quick.",
        "tasks": [
            {"task_id": pick["id"], "minutes": 30, "rationale": "Quick win to start the week."},
            {"task_id": str(uuid.uuid4()), "minutes": 600},  # unknown: dropped
            {"task_id": first["id"], "minutes": 5000},  # clamped to 1440
        ],
    }

    plan = make_plan(api, ada, end_date="2026-11-30")  # one day

    assert plan["summary"] == "Starts with the reading, which is quick."
    titles = [s["title"] for s in plan["sessions"]]
    assert titles[0] == "AI's pick"
    assert plan["sessions"][0]["rationale"] == "Quick win to start the week."
    assert plan["sessions"][0]["end_at"] == "2026-11-30T06:30:00Z"  # 30 minutes
    # 1440 minutes don't fit into one day; the rest is reported.
    (left,) = plan["unscheduled"]
    assert left["task_id"] == first["id"]
    assert left["reason"].startswith("Needs about 24 h, but only ")


def test_the_students_own_estimate_beats_the_ais_minutes(
    api: TestClient, ada: dict[str, str], fake_ai: FakeAIService, clock: Clock
) -> None:
    task = add_task(api, ada, estimated_minutes=30)
    fake_ai.answer = {"tasks": [{"task_id": task["id"], "minutes": 300}]}

    plan = make_plan(api, ada)

    assert [(s["start_at"], s["end_at"]) for s in plan["sessions"]] == [
        ("2026-11-30T06:00:00Z", "2026-11-30T06:30:00Z"),
    ]


def test_an_ai_order_that_fits_less_is_replaced_by_the_backends(
    api: TestClient, ada: dict[str, str], fake_ai: FakeAIService, clock: Clock
) -> None:
    due = add_task(api, ada, title="Due Monday", due_at="2026-11-30T07:00:00Z", estimated_minutes=60)
    later = add_task(api, ada, title="No deadline", estimated_minutes=60)
    fake_ai.answer = {"summary": "Later first.", "tasks": [{"task_id": later["id"]}, {"task_id": due["id"]}]}

    plan = make_plan(api, ada)

    assert plan["summary"] == SUMMARY_DEFAULT_ORDER
    assert [s["title"] for s in plan["sessions"]] == ["Due Monday", "No deadline"]


@pytest.mark.parametrize(
    "failure",
    [
        {"status": 500},
        {"error": httpx2.ReadTimeout("slow")},
        {"raw": b"not json"},
        {"answer": {"tasks": "nope"}},
        {"answer": {"tasks": [{"task_id": "not-an-id"}]}},
    ],
)
def test_without_the_ai_the_backend_still_makes_the_plan(
    api: TestClient, ada: dict[str, str], fake_ai: FakeAIService, clock: Clock, failure: dict[str, Any]
) -> None:
    add_task(api, ada, estimated_minutes=60)
    for name, value in failure.items():
        setattr(fake_ai, name, value)

    plan = make_plan(api, ada)

    assert plan["summary"] == SUMMARY_WITHOUT_AI
    assert len(plan["sessions"]) == 1


def test_the_job_is_running_and_no_transaction_is_open_while_the_ai_works(
    api: TestClient, ada: dict[str, str], fake_ai: FakeAIService, clock: Clock, engine: Engine
) -> None:
    add_task(api, ada)
    seen: list[JobStatus] = []

    def during_the_ai_call() -> None:
        with Session(engine) as session:
            seen.extend(session.scalars(select(Job.status)))
            # A write would wait (or fail on SQLite) if the job held a transaction.
            session.get(Job, session.scalars(select(Job.id)).one()).error_message = "probe"
            session.commit()

    fake_ai.on_request = during_the_ai_call
    make_plan(api, ada)

    assert seen == [JobStatus.RUNNING]


def test_a_job_already_reported_as_failed_saves_no_plan(
    api: TestClient, ada: dict[str, str], fake_ai: FakeAIService, clock: Clock, engine: Engine
) -> None:
    add_task(api, ada)

    def reported_as_failed_meanwhile() -> None:
        # What `GET jobs/{id}` does after JOB_STALE_MINUTES while the AI is slow.
        with Session(engine) as session:
            job = session.scalars(select(Job)).one()
            job.status = JobStatus.FAILED
            job.error_message = "The study plan couldn't be made. Please try again."
            job.updated_at = clock()
            session.commit()

    fake_ai.on_request = reported_as_failed_meanwhile
    job = generate(api, ada).json()

    finished = api.get(f"{JOBS}/{job['id']}", headers=ada).json()
    assert finished["status"] == "failed"
    assert finished["result_id"] is None
    with Session(engine) as session:
        assert session.scalars(select(StudyPlan)).all() == []


def test_a_job_fails_with_a_readable_message_when_planning_breaks(
    api: TestClient, ada: dict[str, str], clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_task(api, ada)

    def broken(*_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("bug")

    monkeypatch.setattr("app.study_planning.schedule", broken)
    job = generate(api, ada).json()

    finished = api.get(f"{JOBS}/{job['id']}", headers=ada).json()
    assert finished["status"] == "failed"
    assert finished["error_message"] == "The study plan couldn't be made. Please try again."
    assert finished["result_id"] is None


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"start_date": "2026-11-28", "end_date": "2026-11-30"}, "The start date can't be in the past."),
        ({"end_date": "2026-11-29"}, "The end date must be on or after the start date."),
        ({"end_date": "2026-12-14"}, "A study plan can cover at most 14 days."),
        ({"daily_study_minutes": 29}, "Daily study time must be at least 30 minutes."),
        ({"daily_study_minutes": 721}, "Daily study time can be at most 720 minutes."),
        ({"task_ids": []}, "Tasks must have at least 1 item."),
        ({"task_ids": ["not-an-id"]}, "Tasks isn't a valid id."),
        ({"task_ids": [str(uuid.uuid4())]}, "A chosen task doesn't exist any more. Choose the tasks again."),
        ({"start_date": "30.11.2026"}, "Use a date in the form YYYY-MM-DD"),
    ],
)
def test_requests_outside_the_limits_are_422(
    api: TestClient, ada: dict[str, str], clock: Clock, fields: dict[str, Any], message: str
) -> None:
    add_task(api, ada)
    response = generate(api, ada, **fields)
    assert response.status_code == 422
    assert message in detail(response)


def test_14_days_from_today_are_allowed(api: TestClient, ada: dict[str, str], clock: Clock) -> None:
    add_task(api, ada)
    # Today in Istanbul is Sunday 2026-11-29 (21:00), so today is allowed as a start.
    assert generate(api, ada, start_date="2026-11-29", end_date="2026-12-12").status_code == 202


def test_today_is_the_students_today(api: TestClient, ada: dict[str, str], clock: Clock) -> None:
    add_task(api, ada)
    # 18:00 UTC is already Monday in Tokyo, so Sunday is in the past there.
    tokyo = {**ada, "X-Timezone": "Asia/Tokyo"}
    assert generate(api, tokyo, start_date="2026-11-29").status_code == 422
    assert generate(api, ada, start_date="2026-11-29").status_code == 202


def test_nothing_to_plan_is_422(api: TestClient, ada: dict[str, str], bob: dict[str, str], clock: Clock) -> None:
    response = generate(api, ada)
    assert response.status_code == 422
    assert detail(response) == "You have no open tasks to plan. Add a task first."

    done = add_task(api, ada)
    api.patch(f"{TASKS}/{done['id']}", json={"status": "done"}, headers=ada)
    assert generate(api, ada).status_code == 422
    response = generate(api, ada, task_ids=[done["id"]])
    assert detail(response) == "A chosen task is already done. Choose only open tasks."

    bobs = add_task(api, bob)
    response = generate(api, ada, task_ids=[bobs["id"]])
    assert response.status_code == 422
    assert detail(response) == "A chosen task doesn't exist any more. Choose the tasks again."


def test_jobs_are_private_and_expire_24_hours_after_they_finish(
    api: TestClient, ada: dict[str, str], bob: dict[str, str], clock: Clock
) -> None:
    add_task(api, ada)
    job = generate(api, ada).json()

    assert api.get(f"{JOBS}/{job['id']}", headers=bob).status_code == 404
    assert api.get(f"{JOBS}/not-an-id", headers=ada).status_code == 404
    assert api.get(f"{JOBS}/{uuid.uuid4()}", headers=ada).status_code == 404

    clock.now = NOW + timedelta(hours=23, minutes=59)
    assert api.get(f"{JOBS}/{job['id']}", headers=ada).status_code == 200
    clock.now = NOW + timedelta(hours=24)
    response = api.get(f"{JOBS}/{job['id']}", headers=ada)
    assert response.status_code == 404
    assert detail(response) == "This job doesn't exist or has expired."


def test_a_job_that_stopped_running_is_reported_as_failed(
    api: TestClient, ada: dict[str, str], clock: Clock, engine: Engine
) -> None:
    student_id = uuid.UUID(api.get("/api/v1/users/me", headers=ada).json()["id"])
    with Session(engine) as session:
        # E.g. the server restarted while the job ran.
        job = Job(student_id=student_id, type="study_plan_generation", status=JobStatus.RUNNING,
                  created_at=NOW, updated_at=NOW)
        session.add(job)
        session.commit()
        job_id = job.id

    clock.now = NOW + timedelta(minutes=9)
    assert api.get(f"{JOBS}/{job_id}", headers=ada).json()["status"] == "running"
    clock.now = NOW + timedelta(minutes=10)
    stale = api.get(f"{JOBS}/{job_id}", headers=ada).json()
    assert stale["status"] == "failed"
    assert stale["error_message"] == "The study plan couldn't be made. Please try again."


def test_generate_needs_a_sign_in(api: TestClient) -> None:
    assert api.post(f"{PLANS}/generate", json={"start_date": "2026-11-30", "end_date": "2026-11-30"}).status_code == 401
    assert api.get(f"{JOBS}/{uuid.uuid4()}").status_code == 401


# --- get, current, confirm, discard -----------------------------------------------------


def test_current_is_only_the_confirmed_plan(api: TestClient, ada: dict[str, str], clock: Clock) -> None:
    add_task(api, ada)
    response = api.get(f"{PLANS}/current", headers=ada)
    assert response.status_code == 404
    assert detail(response) == "You don't have a saved study plan yet."

    plan = make_plan(api, ada)
    assert api.get(f"{PLANS}/current", headers=ada).status_code == 404  # proposed is never current

    confirmed = api.post(f"{PLANS}/{plan['id']}/confirm", headers=ada)
    assert confirmed.status_code == 200
    assert confirmed.json() == {**plan, "status": "confirmed"}
    assert api.get(f"{PLANS}/current", headers=ada).json() == {**plan, "status": "confirmed"}


def test_confirming_replaces_the_previous_plan(api: TestClient, ada: dict[str, str], clock: Clock) -> None:
    add_task(api, ada)
    old = make_plan(api, ada)
    api.post(f"{PLANS}/{old['id']}/confirm", headers=ada)
    new = make_plan(api, ada)

    assert api.get(f"{PLANS}/current", headers=ada).json()["id"] == old["id"]
    assert api.post(f"{PLANS}/{new['id']}/confirm", headers=ada).status_code == 200

    assert api.get(f"{PLANS}/current", headers=ada).json()["id"] == new["id"]
    assert api.get(f"{PLANS}/{old['id']}", headers=ada).status_code == 404


def test_confirm_errors(api: TestClient, ada: dict[str, str], bob: dict[str, str], clock: Clock) -> None:
    add_task(api, ada)
    plan = make_plan(api, ada)

    assert api.post(f"{PLANS}/{plan['id']}/confirm", headers=bob).status_code == 404
    assert api.post(f"{PLANS}/not-an-id/confirm", headers=ada).status_code == 404
    assert api.post(f"{PLANS}/{plan['id']}/confirm", headers=ada).status_code == 200
    again = api.post(f"{PLANS}/{plan['id']}/confirm", headers=ada)
    assert again.status_code == 409
    assert detail(again) == "This study plan is already saved."


def test_a_proposed_plan_expires_after_24_hours(api: TestClient, ada: dict[str, str], clock: Clock) -> None:
    add_task(api, ada)
    plan = make_plan(api, ada)

    clock.now = NOW + timedelta(hours=24)
    response = api.get(f"{PLANS}/{plan['id']}", headers=ada)
    assert response.status_code == 410
    assert detail(response) == "This suggested plan has expired. Make a new one."
    assert api.post(f"{PLANS}/{plan['id']}/confirm", headers=ada).status_code == 410
    # A new plan doesn't remove it right away: it still answers 410 ("expired"), not 404.
    make_plan(api, ada)
    assert api.get(f"{PLANS}/{plan['id']}", headers=ada).status_code == 410
    # It can still be discarded.
    assert api.delete(f"{PLANS}/{plan['id']}", headers=ada).status_code == 204


def test_long_expired_suggestions_are_removed(api: TestClient, ada: dict[str, str], clock: Clock) -> None:
    add_task(api, ada)
    plan = make_plan(api, ada)

    clock.now = NOW + timedelta(hours=48)
    make_plan(api, ada, start_date="2026-12-01", end_date="2026-12-01")
    assert api.get(f"{PLANS}/{plan['id']}", headers=ada).status_code == 404


def test_a_confirmed_plan_never_expires(api: TestClient, ada: dict[str, str], clock: Clock) -> None:
    add_task(api, ada)
    plan = make_plan(api, ada)
    api.post(f"{PLANS}/{plan['id']}/confirm", headers=ada)

    clock.now = NOW + timedelta(days=30)
    assert api.get(f"{PLANS}/{plan['id']}", headers=ada).status_code == 200
    assert api.get(f"{PLANS}/current", headers=ada).status_code == 200


def test_discard_a_proposed_plan(api: TestClient, ada: dict[str, str], bob: dict[str, str], clock: Clock) -> None:
    add_task(api, ada)
    plan = make_plan(api, ada)

    assert api.delete(f"{PLANS}/{plan['id']}", headers=bob).status_code == 404
    assert api.delete(f"{PLANS}/{plan['id']}", headers=ada).status_code == 204
    assert api.get(f"{PLANS}/{plan['id']}", headers=ada).status_code == 404
    assert api.delete(f"{PLANS}/{plan['id']}", headers=ada).status_code == 404  # the app treats it as done


def test_the_confirmed_plan_cant_be_discarded(api: TestClient, ada: dict[str, str], clock: Clock) -> None:
    add_task(api, ada)
    plan = make_plan(api, ada)
    api.post(f"{PLANS}/{plan['id']}/confirm", headers=ada)

    response = api.delete(f"{PLANS}/{plan['id']}", headers=ada)
    assert response.status_code == 409
    assert detail(response) == "Your saved study plan can't be discarded. Make a new plan to replace it."


def test_plans_are_private(api: TestClient, ada: dict[str, str], bob: dict[str, str], clock: Clock) -> None:
    add_task(api, ada)
    plan = make_plan(api, ada)
    api.post(f"{PLANS}/{plan['id']}/confirm", headers=ada)

    assert api.get(f"{PLANS}/{plan['id']}", headers=bob).status_code == 404
    assert api.get(f"{PLANS}/current", headers=bob).status_code == 404
    assert api.get(f"{PLANS}/{uuid.uuid4()}", headers=ada).status_code == 404


def test_a_session_keeps_its_task_id_after_the_task_is_deleted(api: TestClient, ada: dict[str, str], clock: Clock) -> None:
    task = add_task(api, ada, estimated_minutes=30)
    plan = make_plan(api, ada)
    api.delete(f"{TASKS}/{task['id']}", headers=ada)

    again = api.get(f"{PLANS}/{plan['id']}", headers=ada).json()
    assert again["sessions"][0]["task_id"] == task["id"]
    assert again["sessions"][0]["title"] == "Essay"


def test_the_plan_matches_the_apps_dto(api: TestClient, ada: dict[str, str], clock: Clock) -> None:
    # The fields android/.../dto/StudyPlanDtos.kt reads, with their JSON types.
    add_task(api, ada, due_at="2026-11-30T07:00:00Z", estimated_minutes=600)
    plan = make_plan(api, ada)
    text = json.dumps(plan)
    assert "student_id" not in text and "expires_at" not in text and "used_ai" not in text
    (left,) = plan["unscheduled"]
    assert set(left) == {"task_id", "title", "reason"} and isinstance(left["task_id"], str)
    for session in plan["sessions"]:
        assert session["start_at"].endswith("Z") and session["end_at"].endswith("Z")
