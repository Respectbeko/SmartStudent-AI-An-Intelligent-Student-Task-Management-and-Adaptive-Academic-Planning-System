"""AIClient on its own: the cap on calls running at once."""

import threading
import uuid
from zoneinfo import ZoneInfo

import httpx2
import pytest

from app.ai_client import AIClient, AIServiceError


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
