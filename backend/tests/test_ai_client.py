"""AIClient on its own: the cap on calls running at once."""

import threading
import uuid
from zoneinfo import ZoneInfo

import httpx2
import pytest

from app.ai_client import AIClient, AIServiceError, parse_plan_advice


def test_calls_beyond_the_cap_fail_at_once_and_free_slots_are_reused() -> None:
    release = threading.Event()
    inside = threading.Semaphore(0)

    def slow(_request: httpx2.Request) -> httpx2.Response:
        inside.release()
        release.wait(5)
        return httpx2.Response(200, json={"proposals": []})

    client = AIClient(
        "http://ai.test", "key", timeout=5, transport=httpx2.MockTransport(slow), max_concurrent_calls=2
    )

    def call() -> None:
        client.extract_tasks(student_id=uuid.uuid4(), text="x", zone=ZoneInfo("UTC"))

    workers = [threading.Thread(target=call) for _ in range(2)]
    for worker in workers:
        worker.start()
    for _ in workers:
        assert inside.acquire(timeout=5)

    with pytest.raises(AIServiceError) as error:
        call()
    assert error.value.reason == "too many calls at once"

    release.set()
    for worker in workers:
        worker.join(5)
    call()  # both slots are free again


def test_a_failed_call_frees_its_slot() -> None:
    def broken(_request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("refused")

    client = AIClient(
        "http://ai.test", "key", timeout=5, transport=httpx2.MockTransport(broken), max_concurrent_calls=1
    )
    for _ in range(3):
        with pytest.raises(AIServiceError) as error:
            client.extract_tasks(student_id=uuid.uuid4(), text="x", zone=ZoneInfo("UTC"))
        assert error.value.reason != "too many calls at once"


# --- plan-advice (contract v0.5, decision 7) --------------------------------------------

def test_plan_advice_keeps_only_known_tasks_and_clamps_minutes() -> None:
    known, other = uuid.uuid4(), uuid.uuid4()
    body = {
        "summary": "  Front-loads the problem set.  ",
        "tasks": [
            {"task_id": str(uuid.uuid4()), "minutes": 60},  # not the student's task
            {"task_id": str(known), "minutes": 3, "rationale": "Due\nfirst. " + "x" * 400},
            {"task_id": str(known), "minutes": 999},  # repeated: the first one counts
            {"task_id": str(other), "minutes": True},
            "not an object",
            {"task_id": "not-a-uuid"},
        ],
    }

    advice = parse_plan_advice(body, {known, other})

    assert advice.summary == "Front-loads the problem set."
    assert [a.task_id for a in advice.tasks] == [known, other]
    assert advice.tasks[0].minutes == 15
    assert advice.tasks[0].rationale is not None and advice.tasks[0].rationale.startswith("Due first. x")
    assert len(advice.tasks[0].rationale) == 300
    assert advice.tasks[1].minutes is None
    assert parse_plan_advice({"tasks": [{"task_id": str(known), "minutes": 10_000}]}, {known}).tasks[0].minutes == 1440


@pytest.mark.parametrize(
    "body", [None, [], {"tasks": "x"}, {"tasks": []}, {"summary": "only a summary"}, {"tasks": [{"task_id": "x"}]}]
)
def test_unusable_plan_advice_is_an_error_so_the_backend_plans_alone(body: object) -> None:
    with pytest.raises(AIServiceError):
        parse_plan_advice(body, {uuid.uuid4()})
