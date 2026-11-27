"""chat/messages and chat/conversations/{id}/messages (contract "AI chat", v0.4;
backend ⇄ AI call agreed on issue #9)."""

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select, update
from sqlalchemy.orm import Session

from app.ai_client import AI_UNAVAILABLE
from app.models import ChatMessage, ChatRole, Conversation, DocumentStatus, ProposedTask
from app.routers.chat import CONVERSATION_NOT_FOUND, ONE_AT_A_TIME
from app.schemas.chat import EMPTY_REPLY_FALLBACK
from tests.conftest import AI_TEST_URL, FIXED_NOW, TEST_INTERNAL_KEY, FakeAIService
from tests.test_proposals import QUIZ, _add_document

SEND = "/api/v1/chat/messages"


def history_url(conversation_id: str) -> str:
    return f"/api/v1/chat/conversations/{conversation_id}/messages"


def answer(content: str = "Here you go.", proposals: list[Any] | None = None, **extra: Any) -> dict[str, Any]:
    return {"content": content, "proposals": proposals or [], "citations": [], "warnings": [], **extra}


def send(api: TestClient, headers: dict[str, str], message: str = "Hi", **fields: Any) -> Any:
    response = api.post(SEND, json={"message": message, **fields}, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def count(engine: Engine, model: type) -> int:
    with Session(engine) as session:
        return session.scalar(select(func.count()).select_from(model)) or 0


@pytest.fixture(autouse=True)
def _default_answer(fake_ai: FakeAIService) -> None:
    fake_ai.answer = answer()


# --- Sending ------------------------------------------------------------------


def test_a_first_message_starts_a_conversation_and_calls_the_ai_as_agreed(
    api: TestClient, ada: dict[str, str], fake_ai: FakeAIService
) -> None:
    body = send(api, ada, "  When is my OS exam?  ")

    reply = body["reply"]
    assert set(reply) == {"id", "role", "content", "created_at", "citations", "proposed_tasks"}
    assert (reply["role"], reply["content"], reply["citations"], reply["proposed_tasks"]) == (
        "assistant", "Here you go.", [], []
    )
    uuid.UUID(body["conversation_id"])
    uuid.UUID(reply["id"])

    request = fake_ai.requests[-1]
    student_id = api.get("/api/v1/users/me", headers=ada).json()["id"]
    assert str(request.url) == f"{AI_TEST_URL}/internal/v1/chat"
    assert request.headers["X-Internal-API-Key"] == TEST_INTERNAL_KEY
    assert request.headers["X-Student-ID"] == student_id
    assert request.headers["X-Timezone"] == "Europe/Istanbul"
    assert fake_ai.last_body == {
        "student_id": student_id,
        "conversation_id": body["conversation_id"],
        "message": "When is my OS exam?",
        "history": [],
        "document_ids": [],  # no ready documents: an explicit empty list (decision 7)
        "timezone": "Europe/Istanbul",
        "current_time_utc": FIXED_NOW.isoformat().replace("+00:00", "Z"),
    }


def test_extract_tasks_sends_the_student_and_zone_headers_too(
    api: TestClient, ada: dict[str, str], fake_ai: FakeAIService
) -> None:
    fake_ai.answer = {"proposals": [], "warnings": []}
    api.post("/api/v1/tasks/extract", json={"text": "nothing"}, headers=ada)
    student_id = api.get("/api/v1/users/me", headers=ada).json()["id"]
    assert fake_ai.requests[-1].headers["X-Student-ID"] == student_id
    assert fake_ai.requests[-1].headers["X-Timezone"] == "Europe/Istanbul"


def test_a_conversation_continues_with_its_history_oldest_first(
    api: TestClient, ada: dict[str, str], fake_ai: FakeAIService
) -> None:
    first = send(api, ada, "Hello")
    fake_ai.answer = answer("Second answer")
    second = send(api, ada, "And then?", conversation_id=first["conversation_id"])

    assert second["conversation_id"] == first["conversation_id"]
    assert fake_ai.last_body["history"] == [
        {"role": "user", "content": "Hello"},
        {"role": "assistant", "content": "Here you go."},
    ]
    messages = api.get(history_url(first["conversation_id"]), headers=ada).json()
    assert [(m["role"], m["content"]) for m in messages] == [
        ("user", "Hello"), ("assistant", "Here you go."), ("user", "And then?"), ("assistant", "Second answer"),
    ]
    assert messages[1]["id"] == first["reply"]["id"]
    assert len({m["id"] for m in messages}) == 4


def test_the_ai_sees_only_the_last_10_messages(api: TestClient, ada: dict[str, str], fake_ai: FakeAIService) -> None:
    conversation_id = send(api, ada, "m0")["conversation_id"]
    for number in range(1, 7):
        send(api, ada, f"m{number}", conversation_id=conversation_id)

    send(api, ada, "m7", conversation_id=conversation_id)

    history = fake_ai.last_body["history"]
    assert len(history) == 10
    # 14 earlier messages (m0..m6 and their replies); the oldest 4 are left out.
    assert history[0] == {"role": "user", "content": "m2"}
    assert history[-1] == {"role": "assistant", "content": "Here you go."}


# --- Conversations that can't be continued -------------------------------------


def test_unknown_malformed_or_another_students_conversation_is_404(
    api: TestClient, ada: dict[str, str], bob: dict[str, str], fake_ai: FakeAIService
) -> None:
    bobs = send(api, bob, "Bob's question")["conversation_id"]
    calls = len(fake_ai.requests)

    for conversation_id in (str(uuid.uuid4()), "not-an-id", bobs, "", "x" * 500):
        response = api.post(SEND, json={"message": "Hi", "conversation_id": conversation_id}, headers=ada)
        assert response.status_code == 404, conversation_id
        assert response.json() == {"detail": CONVERSATION_NOT_FOUND}
        if conversation_id:
            assert api.get(history_url(conversation_id), headers=ada).status_code == 404

    assert len(fake_ai.requests) == calls  # the AI isn't asked


def test_a_conversation_expires_after_7_days_without_a_message(
    api: TestClient, ada: dict[str, str], engine: Engine
) -> None:
    conversation_id = send(api, ada)["conversation_id"]

    def last_message(days_ago: float) -> None:
        with Session(engine) as session:
            session.execute(
                update(Conversation).values(
                    last_message_at=datetime.now(timezone.utc) - timedelta(days=days_ago)
                )
            )
            session.commit()

    last_message(6.9)
    assert api.get(history_url(conversation_id), headers=ada).status_code == 200
    send(api, ada, "Still here", conversation_id=conversation_id)  # and this resets the clock

    last_message(7.1)
    response = api.post(SEND, json={"message": "Hi", "conversation_id": conversation_id}, headers=ada)
    assert response.status_code == 404
    assert api.get(history_url(conversation_id), headers=ada).status_code == 404


# --- Failures save nothing ------------------------------------------------------


@pytest.mark.parametrize(
    "failure",
    [
        {"status": 500},
        {"raw": b"not json"},
        {"answer": {"content": 42}},
        {"answer": ["not", "an", "object"]},
    ],
)
def test_an_ai_failure_is_503_and_saves_nothing(
    api: TestClient, ada: dict[str, str], engine: Engine, fake_ai: FakeAIService, failure: dict[str, Any]
) -> None:
    for name, value in failure.items():
        setattr(fake_ai, name, value)

    response = api.post(SEND, json={"message": "Hi", "client_message_id": str(uuid.uuid4())}, headers=ada)

    assert response.status_code == 503
    assert response.json() == {"detail": AI_UNAVAILABLE}
    assert count(engine, Conversation) == count(engine, ChatMessage) == 0


def test_a_retry_after_a_failure_asks_the_ai_again(
    api: TestClient, ada: dict[str, str], fake_ai: FakeAIService
) -> None:
    client_id = str(uuid.uuid4())
    fake_ai.status = 500
    assert api.post(SEND, json={"message": "Hi", "client_message_id": client_id}, headers=ada).status_code == 503

    fake_ai.status = 200
    body = send(api, ada, "Hi", client_message_id=client_id)

    assert body["reply"]["content"] == "Here you go."
    assert len(fake_ai.requests) == 2


# --- client_message_id ----------------------------------------------------------


def test_a_repeated_client_message_id_returns_the_stored_reply_without_asking_the_ai(
    api: TestClient, ada: dict[str, str], engine: Engine, fake_ai: FakeAIService
) -> None:
    client_id = str(uuid.uuid4())
    first = send(api, ada, "Hi", client_message_id=client_id)
    other = send(api, ada, "Something else")["conversation_id"]
    fake_ai.answer = answer("A different answer")

    # Even when the retry names another conversation, it gets the original reply.
    again = send(api, ada, "Hi", client_message_id=client_id, conversation_id=other)

    assert again == first
    assert len(fake_ai.requests) == 2
    assert count(engine, ChatMessage) == 4


def test_client_message_ids_are_per_student(
    api: TestClient, ada: dict[str, str], bob: dict[str, str], fake_ai: FakeAIService
) -> None:
    client_id = str(uuid.uuid4())
    adas = send(api, ada, "Hi", client_message_id=client_id)
    fake_ai.answer = answer("Bob's answer")

    bobs = send(api, bob, "Hi", client_message_id=client_id)

    assert bobs["reply"]["content"] == "Bob's answer"
    assert bobs["conversation_id"] != adas["conversation_id"]


def test_the_same_message_answered_twice_at_once_returns_one_stored_reply(
    api: TestClient, ada: dict[str, str], engine: Engine, fake_ai: FakeAIService
) -> None:
    client_id = uuid.uuid4()
    student_id = uuid.UUID(api.get("/api/v1/users/me", headers=ada).json()["id"])

    def other_request_finishes_first() -> None:
        with Session(engine) as session:
            conversation = Conversation(student_id=student_id)
            session.add(conversation)
            session.flush()
            session.add_all([
                ChatMessage(conversation_id=conversation.id, student_id=student_id, position=0,
                            role=ChatRole.USER, content="Hi", client_message_id=client_id),
                ChatMessage(conversation_id=conversation.id, student_id=student_id, position=1,
                            role=ChatRole.ASSISTANT, content="The first attempt's answer"),
            ])
            session.commit()

    fake_ai.on_request = other_request_finishes_first

    body = send(api, ada, "Hi", client_message_id=str(client_id))

    assert body["reply"]["content"] == "The first attempt's answer"
    assert count(engine, ChatMessage) == 2


def test_two_messages_in_one_conversation_at_once_is_409(
    api: TestClient, ada: dict[str, str], engine: Engine, fake_ai: FakeAIService
) -> None:
    conversation_id = uuid.UUID(send(api, ada)["conversation_id"])
    student_id = uuid.UUID(api.get("/api/v1/users/me", headers=ada).json()["id"])

    def another_message_takes_the_place() -> None:
        with Session(engine) as session:
            session.add_all([
                ChatMessage(conversation_id=conversation_id, student_id=student_id, position=2,
                            role=ChatRole.USER, content="Other"),
                ChatMessage(conversation_id=conversation_id, student_id=student_id, position=3,
                            role=ChatRole.ASSISTANT, content="Other answer"),
            ])
            session.commit()

    fake_ai.on_request = another_message_takes_the_place

    response = api.post(SEND, json={"message": "Hi", "conversation_id": str(conversation_id)}, headers=ada)

    assert response.status_code == 409
    assert response.json() == {"detail": ONE_AT_A_TIME}
    assert count(engine, ChatMessage) == 4


# --- Reply contents ---------------------------------------------------------------


def test_proposed_tasks_are_stored_returned_and_confirmable(
    api: TestClient, ada: dict[str, str], engine: Engine, fake_ai: FakeAIService
) -> None:
    second = {"title": "Lab report", "due_at": "2026-12-04T14:00:00Z", "category": "assignment"}
    fake_ai.answer = answer("I suggest adding these.", [QUIZ, second], citations=[{"document_id": "x"}])

    body = send(api, ada, "Add my quiz and lab report")

    reply = body["reply"]
    assert reply["citations"] == []  # documents come in Sprint 4
    quiz, lab = reply["proposed_tasks"]
    assert (quiz["title"], quiz["category"], quiz["priority"]) == ("Data Mining quiz", "quiz", "high")
    assert (quiz["due_date_only"], quiz["due_date"], quiz["due_at"]) == (True, "2026-12-02", "2026-12-02T20:59:00Z")
    assert (lab["title"], lab["due_at"], lab["due_date_only"]) == ("Lab report", "2026-12-04T14:00:00Z", False)
    assert count(engine, ProposedTask) == 2
    assert api.get("/api/v1/tasks", headers=ada).json() == []

    # The same proposals come back with the conversation.
    messages = api.get(history_url(body["conversation_id"]), headers=ada).json()
    assert messages[1]["proposed_tasks"] == reply["proposed_tasks"]

    confirmed = api.post(
        "/api/v1/tasks/proposals/confirm",
        headers=ada,
        json={"tasks": [{"proposal_id": quiz["id"], "title": quiz["title"], "due_date_only": True,
                         "due_date": "2026-12-02", "priority": "high"}]},
    )
    assert confirmed.status_code == 201, confirmed.text
    assert confirmed.json()[0]["category"] == "quiz"


def test_an_empty_reply_is_allowed_only_with_proposals(
    api: TestClient, ada: dict[str, str], fake_ai: FakeAIService
) -> None:
    fake_ai.answer = answer("   ", [QUIZ])
    with_proposals = send(api, ada)["reply"]
    assert with_proposals["content"] == ""
    assert len(with_proposals["proposed_tasks"]) == 1

    fake_ai.answer = {"content": None, "proposals": None}
    empty = send(api, ada)
    assert empty["reply"]["content"] == EMPTY_REPLY_FALLBACK
    # Stored that way, so the conversation shows the same text later.
    messages = api.get(history_url(empty["conversation_id"]), headers=ada).json()
    assert messages[1]["content"] == EMPTY_REPLY_FALLBACK
    # ... and the AI sees it as the earlier answer, not an empty one.
    fake_ai.answer = answer()
    send(api, ada, "Try again", conversation_id=empty["conversation_id"])
    assert fake_ai.last_body["history"][1] == {"role": "assistant", "content": EMPTY_REPLY_FALLBACK}


def test_the_ai_sees_what_it_proposed_earlier(
    api: TestClient, ada: dict[str, str], fake_ai: FakeAIService
) -> None:
    timed = {"title": "Lab report", "due_at": "2026-12-04T14:00:00Z"}
    open_ended = {"title": "Read chapter 4"}
    fake_ai.answer = answer("", [QUIZ])
    conversation_id = send(api, ada, "Add my quiz")["conversation_id"]
    fake_ai.answer = answer("Added two more.", [timed, open_ended])
    send(api, ada, "And the lab report and the reading", conversation_id=conversation_id)

    fake_ai.answer = answer()
    send(api, ada, "Make the quiz high priority", conversation_id=conversation_id)

    history = fake_ai.last_body["history"]
    assert history[1] == {"role": "assistant", "content": "Suggested tasks: Data Mining quiz (due 2026-12-02)."}
    assert history[3] == {
        "role": "assistant",
        "content": "Added two more.\n\nSuggested tasks: Lab report (due 2026-12-04T14:00:00Z); Read chapter 4 (no deadline).",
    }
    # The app still gets the reply as stored: no text, only the proposals.
    messages = api.get(history_url(conversation_id), headers=ada).json()
    assert messages[1]["content"] == ""


def test_message_rules(api: TestClient, ada: dict[str, str], fake_ai: FakeAIService) -> None:
    for message in ("", "   ", "x" * 2001):
        assert api.post(SEND, json={"message": message}, headers=ada).status_code == 422
    assert send(api, ada, "x" * 2000)["reply"]["role"] == "assistant"
    assert api.post(SEND, json={"message": "Hi"}).status_code == 401
    assert api.get(history_url(str(uuid.uuid4()))).status_code == 401


def test_documents_must_be_the_students_and_ready(
    api: TestClient, ada: dict[str, str], bob: dict[str, str], engine: Engine, fake_ai: FakeAIService
) -> None:
    ready = _add_document(engine, "ada@uni.edu", DocumentStatus.READY)
    processing = _add_document(engine, "ada@uni.edu", DocumentStatus.PROCESSING)
    failed = _add_document(engine, "ada@uni.edu", DocumentStatus.FAILED)
    bobs = _add_document(engine, "bob@uni.edu", DocumentStatus.READY)

    def status_of(document_id: str) -> int:
        return api.post(SEND, json={"message": "Hi", "document_ids": [document_id]}, headers=ada).status_code

    assert status_of(bobs) == 404
    assert status_of(str(uuid.uuid4())) == 404
    assert status_of(processing) == 409
    assert status_of(failed) == 409
    send(api, ada, "Hi", document_ids=[ready, ready])
    assert fake_ai.last_body["document_ids"] == [ready]  # each document once
