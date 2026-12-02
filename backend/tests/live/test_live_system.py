"""Integration tests against the real system (Sprint 5): a running backend,
Person Z's AI service and Ollama, over HTTP like the app.

Skipped unless `LIVE_API_URL` is set, e.g.

    LIVE_API_URL=http://127.0.0.1:8000/api/v1
    LIVE_AI_URL=http://127.0.0.1:8001              # optional: checks the AI service directly
    LIVE_INTERNAL_API_KEY=<the shared key>         # with LIVE_AI_URL

Every test signs up new students, so the database can be any throwaway one
(never real data). Model answers vary, so the tests check what the backend
guarantees (status codes, ownership, proposals saved only after confirming,
citations only to the student's documents) and only the plainest facts of
the answers. `README.md` → "Tests" explains how to start the system for them.
"""

import io
import os
import time
import uuid
from collections.abc import Iterator
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import httpx2
import pytest
from pypdf import PdfWriter

from app.study_planning import SUMMARY_WITHOUT_AI
from app.uploads import PDF_UNREADABLE

API_URL = os.environ.get("LIVE_API_URL", "").rstrip("/")
AI_URL = os.environ.get("LIVE_AI_URL", "").rstrip("/")
INTERNAL_KEY = os.environ.get("LIVE_INTERNAL_API_KEY", "")
SAMPLE_PDF = Path(__file__).resolve().parents[3] / "ai-service" / "tests" / "fixtures" / "sample_syllabus.pdf"

pytestmark = pytest.mark.skipif(not API_URL, reason="set LIVE_API_URL to run the live system tests")

PASSWORD = "correct horse battery"
ZONE = "Europe/Istanbul"
# The app waits 90 s; jobs and documents take longer on a cold model.
REQUEST_TIMEOUT = 100
DOCUMENT_TIMEOUT = 600
JOB_TIMEOUT = 660


@pytest.fixture(scope="module")
def http() -> Iterator[httpx2.Client]:
    with httpx2.Client(base_url=API_URL, timeout=REQUEST_TIMEOUT) as client:
        health = client.get("/health")
        assert health.status_code == 200, f"backend not reachable at {API_URL}"
        yield client


def new_student(http: httpx2.Client, name: str) -> dict[str, str]:
    email = f"live-{name.lower()}-{uuid.uuid4().hex[:10]}@uni.edu"
    registered = http.post("/auth/register", json={"email": email, "password": PASSWORD, "full_name": name})
    assert registered.status_code == 201, registered.text
    login = http.post("/auth/login", json={"email": email, "password": PASSWORD})
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}", "X-Timezone": ZONE}


@pytest.fixture
def ada(http: httpx2.Client) -> dict[str, str]:
    return new_student(http, "Ada")


@pytest.fixture
def bob(http: httpx2.Client) -> dict[str, str]:
    return new_student(http, "Bob")


def ok(response: httpx2.Response, status: int = 200) -> Any:
    assert response.status_code == status, f"{response.request.method} {response.request.url}: {response.text}"
    return response.json() if response.content else None


def wait_for(read: Any, done: Any, seconds: float, what: str) -> Any:
    deadline = time.monotonic() + seconds
    while True:
        value = read()
        if done(value):
            return value
        assert time.monotonic() < deadline, f"{what} not done after {seconds} s: {value}"
        time.sleep(2)


def finished_job(http: httpx2.Client, headers: dict[str, str], job_id: str) -> dict[str, Any]:
    job = wait_for(
        lambda: ok(http.get(f"/jobs/{job_id}", headers=headers)),
        lambda j: j["status"] in ("succeeded", "failed"),
        JOB_TIMEOUT,
        "job",
    )
    assert job["status"] == "succeeded", job
    return job


def titles(http: httpx2.Client, headers: dict[str, str]) -> list[str]:
    return sorted(task["title"] for task in ok(http.get("/tasks", headers=headers)))


def me(http: httpx2.Client, headers: dict[str, str]) -> str:
    return ok(http.get("/users/me", headers=headers))["id"]


# --- Tasks and chat ------------------------------------------------------------------


def test_extracted_tasks_are_only_proposals_until_the_student_confirms(
    http: httpx2.Client, ada: dict[str, str]
) -> None:
    text = "I have a Computer Networks midterm exam on December 15 and a database lab report due December 10."
    found = ok(http.post("/tasks/extract", json={"text": text}, headers=ada))

    assert found["proposed_tasks"], found
    assert titles(http, ada) == []
    first = found["proposed_tasks"][0]
    assert first["source_document_id"] is None
    added = ok(http.post("/tasks/proposals/confirm",
                         json={"tasks": [{"proposal_id": first["id"], "title": first["title"]}]}, headers=ada), 201)
    assert titles(http, ada) == [added[0]["title"]]
    again = http.post("/tasks/proposals/confirm",
                      json={"tasks": [{"proposal_id": first["id"], "title": first["title"]}]}, headers=ada)
    assert again.status_code == 409


def test_chat_reads_the_students_own_tasks_over_mcp(
    http: httpx2.Client, ada: dict[str, str], bob: dict[str, str]
) -> None:
    ok(http.post("/tasks", json={"title": "Quantum basket weaving essay", "priority": "high"}, headers=ada), 201)
    ok(http.post("/tasks", json={"title": "Medieval falconry report"}, headers=bob), 201)

    sent = ok(http.post("/chat/messages", json={"message": "What tasks do I have?"}, headers=ada))

    reply = sent["reply"]["content"].lower()
    assert "quantum basket weaving" in reply, reply
    assert "falconry" not in reply, reply
    messages = ok(http.get(f"/chat/conversations/{sent['conversation_id']}/messages", headers=ada))
    assert [m["role"] for m in messages] == ["user", "assistant"]
    assert http.get(f"/chat/conversations/{sent['conversation_id']}/messages", headers=bob).status_code == 404


def test_a_task_described_in_chat_is_proposed_not_saved(http: httpx2.Client, ada: dict[str, str]) -> None:
    sent = ok(http.post("/chat/messages",
                        json={"message": "Add a task: statistics homework due December 12, high priority."},
                        headers=ada))

    assert sent["reply"]["proposed_tasks"], sent
    assert titles(http, ada) == []


# --- Study plans -------------------------------------------------------------------


def test_the_study_plan_uses_the_ais_advice_and_waits_for_confirmation(
    http: httpx2.Client, ada: dict[str, str]
) -> None:
    start = date.today() + timedelta(days=1)
    for title, days, priority in (("Networks project", 5, "high"), ("History reading", 3, "low")):
        task = {"title": title, "priority": priority, "estimated_minutes": 120,
                "due_date_only": True, "due_date": (start + timedelta(days=days)).isoformat()}
        ok(http.post("/tasks", json=task, headers=ada), 201)

    job = ok(http.post("/study-plans/generate",
                       json={"start_date": start.isoformat(), "end_date": (start + timedelta(days=6)).isoformat()},
                       headers=ada), 202)
    plan = ok(http.get(f"/study-plans/{finished_job(http, ada, job['id'])['result_id']}", headers=ada))

    assert plan["status"] == "proposed"
    assert plan["summary"] != SUMMARY_WITHOUT_AI, "the AI's plan-advice wasn't used"
    assert {s["title"] for s in plan["sessions"]} == {"Networks project", "History reading"}
    assert http.get("/study-plans/current", headers=ada).status_code == 404
    ok(http.post(f"/study-plans/{plan['id']}/confirm", headers=ada))
    assert ok(http.get("/study-plans/current", headers=ada))["id"] == plan["id"]


# --- Documents (RAG) ---------------------------------------------------------------


def ai_ask(student_id: str, document_ids: list[str], question: str) -> dict[str, Any]:
    """Asks the AI service directly, as the backend would for this student."""
    response = httpx2.post(
        f"{AI_URL}/internal/v1/ask",
        headers={"X-Internal-API-Key": INTERNAL_KEY, "X-Student-ID": student_id, "X-Timezone": ZONE},
        json={"student_id": student_id, "question": question, "document_ids": document_ids,
              "timezone": ZONE, "current_time_utc": "2026-12-02T09:00:00Z"},
        timeout=REQUEST_TIMEOUT,
    )
    assert response.status_code == 200, response.text
    return response.json()


QUESTION = "What percentage of the final grade is the midterm exam?"


def test_a_document_is_processed_answered_from_extracted_and_deleted_everywhere(
    http: httpx2.Client, ada: dict[str, str], bob: dict[str, str]
) -> None:
    uploaded = ok(http.post("/documents", headers=ada,
                            files={"file": ("syllabus.pdf", SAMPLE_PDF.read_bytes(), "application/pdf")}), 202)
    document_id = uploaded["id"]
    document = wait_for(
        lambda: ok(http.get(f"/documents/{document_id}", headers=ada)),
        lambda d: d["status"] != "processing",
        DOCUMENT_TIMEOUT,
        "document",
    )
    assert (document["status"], document["page_count"]) == ("ready", 2), document
    assert http.get(f"/documents/{document_id}", headers=bob).status_code == 404

    # Grounded answer with citations to this document only.
    answer = ok(http.post("/assistant/ask", json={"question": QUESTION}, headers=ada))
    assert answer["status"] == "answered", answer
    assert "30" in answer["answer"], answer
    assert answer["citations"]
    for citation in answer["citations"]:
        assert citation["document_id"] == document_id
        assert citation["document_name"] == "syllabus.pdf"
        assert citation["page"] in (None, 1, 2)
    # Bob has no documents: no answer from Ada's.
    assert ok(http.post("/assistant/ask", json={"question": QUESTION}, headers=bob))["status"] == (
        "insufficient_evidence"
    )
    assert http.post("/assistant/ask", json={"question": QUESTION, "document_ids": [document_id]},
                     headers=bob).status_code == 404

    # Chat with the document: any citation points to it.
    sent = ok(http.post("/chat/messages", json={"message": QUESTION, "document_ids": [document_id]}, headers=ada))
    assert all(c["document_id"] == document_id for c in sent["reply"]["citations"]), sent

    # Tasks from the document: proposals from this document, nothing saved.
    job = ok(http.post("/tasks/extract", json={"document_id": document_id}, headers=ada), 202)
    extraction = ok(http.get(f"/tasks/extract/{finished_job(http, ada, job['id'])['result_id']}", headers=ada))
    assert all(p["source_document_id"] == document_id for p in extraction["proposed_tasks"]), extraction
    assert titles(http, ada) == []

    if AI_URL:
        # The AI service keeps Ada's chunks from Bob even when asked directly.
        assert ai_ask(me(http, bob), [document_id], QUESTION)["status"] == "insufficient_evidence"
        assert ai_ask(me(http, ada), [document_id], QUESTION)["status"] == "answered"

    ok(http.delete(f"/documents/{document_id}", headers=ada), 204)
    assert http.get(f"/documents/{document_id}", headers=ada).status_code == 404
    assert ok(http.post("/assistant/ask", json={"question": QUESTION}, headers=ada))["status"] == (
        "insufficient_evidence"
    )
    if AI_URL:
        # No chunks left in the AI service (the delete call runs right away).
        left = wait_for(lambda: ai_ask(me(http, ada), [document_id], QUESTION),
                        lambda a: a["status"] == "insufficient_evidence", 30, "chunk deletion")
        assert left["citations"] == []


def finished_document(http: httpx2.Client, headers: dict[str, str], document_id: str) -> dict[str, Any]:
    return wait_for(
        lambda: ok(http.get(f"/documents/{document_id}", headers=headers)),
        lambda d: d["status"] != "processing",
        DOCUMENT_TIMEOUT,
        "document",
    )


def test_a_damaged_pdf_fails_at_the_backends_own_check(http: httpx2.Client, ada: dict[str, str]) -> None:
    # A PDF header with nothing readable behind it: the backend can't count
    # its pages, so it never reaches the AI service.
    broken = b"%PDF-1.7\n" + os.urandom(2000)
    uploaded = ok(http.post("/documents", headers=ada, files={"file": ("broken.pdf", broken, "application/pdf")}), 202)

    document = finished_document(http, ada, uploaded["id"])

    assert (document["status"], document["error_message"]) == ("failed", PDF_UNREADABLE)


# The AI service's message for a file without text (ai-service/app/rag/extractors.py,
# NO_READABLE_TEXT). The backend has no such text, so seeing it proves the AI
# service's `422 {"error_message"}` reached the student unchanged.
AI_NO_READABLE_TEXT = "This file has no readable text."


def test_a_pdf_without_text_is_rejected_by_the_ai_service_with_its_reason(
    http: httpx2.Client, ada: dict[str, str]
) -> None:
    # Like a scan without a text layer: a valid PDF that passes every check of
    # the backend, but the AI service finds no text in it.
    writer = PdfWriter()
    for _ in range(2):
        writer.add_blank_page(width=595, height=842)
    blank = io.BytesIO()
    writer.write(blank)
    uploaded = ok(http.post("/documents", headers=ada,
                            files={"file": ("scan.pdf", blank.getvalue(), "application/pdf")}), 202)

    document = finished_document(http, ada, uploaded["id"])

    assert (document["status"], document["error_message"]) == ("failed", AI_NO_READABLE_TEXT), document
    # A failed document is never used for answers.
    answer = ok(http.post("/assistant/ask", json={"question": "What is in the scan?"}, headers=ada))
    assert answer == {"status": "insufficient_evidence", "answer": None, "citations": []}
