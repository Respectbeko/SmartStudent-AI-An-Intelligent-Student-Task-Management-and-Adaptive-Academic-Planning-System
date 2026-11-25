"""Chat and extraction bodies, as the app's ChatDtos.kt and ProposedTaskDtos.kt expect them."""

import uuid
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from app.models import TaskCategory, TaskPriority
from app.schemas import (
    ChatMessageResponse,
    ChatSendRequest,
    ChatSendResponse,
    ProposedTaskResponse,
    TaskExtractRequest,
    TaskExtractResponse,
)
from app.schemas.chat import EMPTY_REPLY_FALLBACK

NOW = datetime(2026, 11, 25, 12, 0, tzinfo=timezone.utc)


def proposal() -> ProposedTaskResponse:
    return ProposedTaskResponse(
        id=uuid.uuid4(), title="OS exam", description=None, course=None,
        due_at=None, due_date_only=False, due_date=None,
        priority=TaskPriority.HIGH, category=TaskCategory.EXAM,
        source_document_id=None, evidence=None, expires_at=NOW,
    )


# --- request ------------------------------------------------------------------

def test_send_reads_the_apps_body() -> None:
    client_id = "6f1c2b9e-5b7a-4c1e-9a3d-2f8e7c6b5a41"

    request = ChatSendRequest.model_validate_json(
        '{"message": "  When is the OS exam?  ", "conversation_id": "c1",'
        f' "client_message_id": "{client_id}"}}'
    )

    assert request.message == "When is the OS exam?"
    assert request.conversation_id == "c1"
    assert request.client_message_id == uuid.UUID(client_id)
    assert request.document_ids is None  # all ready documents


def test_send_new_conversation_needs_only_the_message() -> None:
    request = ChatSendRequest.model_validate_json('{"message": "Hi"}')

    assert request.conversation_id is None and request.client_message_id is None


def test_the_limit_counts_trimmed_characters_like_the_app() -> None:
    assert ChatSendRequest(message=" " + "x" * 2000 + " ").message == "x" * 2000
    with pytest.raises(ValidationError):
        ChatSendRequest(message="x" * 2001)
    with pytest.raises(ValidationError):
        ChatSendRequest(message="   ")


def test_an_unknown_conversation_id_is_not_a_validation_error() -> None:
    # The endpoint answers 404 for it, and the app starts a new conversation.
    assert ChatSendRequest(message="Hi", conversation_id="not-a-uuid").conversation_id == "not-a-uuid"


# --- reply ----------------------------------------------------------------------

def reply(content: str, proposals: list[ProposedTaskResponse] | None = None, role: str = "assistant") -> ChatMessageResponse:
    return ChatMessageResponse.model_validate(
        {"id": uuid.uuid4(), "role": role, "content": content, "created_at": NOW,
         "proposed_tasks": proposals or []}
    )


def test_a_reply_with_only_proposals_may_have_empty_content() -> None:
    assert reply("", [proposal()]).content == ""


def test_an_empty_reply_without_proposals_gets_a_fallback_text() -> None:
    assert reply("  ").content == EMPTY_REPLY_FALLBACK


def test_the_reply_body_matches_the_app() -> None:
    conversation_id = uuid.uuid4()

    body = ChatSendResponse(conversation_id=conversation_id, reply=reply("Friday 10:00")).model_dump(mode="json")

    assert set(body) == {"conversation_id", "reply"}
    assert set(body["reply"]) == {"id", "role", "content", "created_at", "citations", "proposed_tasks"}
    assert body["reply"]["role"] == "assistant"
    assert body["reply"]["citations"] == [] and body["reply"]["proposed_tasks"] == []
    assert body["reply"]["created_at"] == "2026-11-25T12:00:00Z"


def test_the_reply_must_come_from_the_assistant() -> None:
    with pytest.raises(ValidationError):
        ChatSendResponse(conversation_id=uuid.uuid4(), reply=reply("echo", role="user"))


# --- tasks/extract --------------------------------------------------------------

def test_extract_takes_exactly_one_source() -> None:
    assert TaskExtractRequest.model_validate({"text": " Lab report due Friday "}).text == "Lab report due Friday"
    assert TaskExtractRequest.model_validate({"document_id": str(uuid.uuid4())}).document_id is not None
    for body in ({}, {"text": "x", "document_id": str(uuid.uuid4())}, {"text": "   "}):
        with pytest.raises(ValidationError):
            TaskExtractRequest.model_validate(body)


def test_extract_response_uses_the_contract_names() -> None:
    body = TaskExtractResponse(proposed_tasks=[proposal()]).model_dump(mode="json")

    assert set(body) == {"proposed_tasks", "warnings"}
    assert body["warnings"] == []
    assert body["proposed_tasks"][0]["category"] == "exam"
