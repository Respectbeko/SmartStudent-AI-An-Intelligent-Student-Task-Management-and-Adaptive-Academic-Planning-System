"""AI chat bodies (contract "AI chat"; the app's ChatDtos.kt)."""

import enum
from datetime import datetime
from typing import Annotated, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.schemas.proposal import ProposedTaskResponse

# Agreed in v0.4: the app checks it before sending; the backend answers 422 above it.
CHAT_MESSAGE_MAX = 2000
DOCUMENT_IDS_MAX = 50
# Shown when the AI returns neither text nor proposed tasks, so the app never
# gets an empty reply (issue #3: the app treats one as an error).
EMPTY_REPLY_FALLBACK = "Sorry, I couldn't find an answer to that. Could you rephrase it?"


class ChatRole(enum.StrEnum):
    USER = "user"
    ASSISTANT = "assistant"


class ChatSendRequest(BaseModel):
    """POST chat/messages. Leave out conversation_id to start a new conversation."""

    message: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=CHAT_MESSAGE_MAX)
    ]
    # Not parsed as a UUID: an unknown or malformed id gets the agreed 404
    # (the app then starts a new conversation), not a 422.
    conversation_id: Annotated[str, Field(min_length=1, max_length=64)] | None = None
    # Omitted or null: all of the student's ready documents (contract v0.3).
    document_ids: Annotated[list[UUID], Field(max_length=DOCUMENT_IDS_MAX)] | None = None
    # v0.4 proposal: the same id on every retry of one message. A repeat that
    # was already answered gets the stored reply instead of a second AI call.
    client_message_id: UUID | None = None


class CitationResponse(BaseModel):
    """Citation. A web-source shape (`source`, `url`) is still open (v0.4 open question 5)."""

    model_config = ConfigDict(from_attributes=True)

    document_id: UUID
    document_name: str
    page: Annotated[int, Field(ge=1)] | None = None  # null when pages don't apply
    location: str | None = None  # e.g. "Sheet 'Grades', rows 4–9"
    excerpt: str


class ChatMessageResponse(BaseModel):
    """ChatMessage. Message ids are globally unique UUIDs (Person J, v0.4)."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    role: ChatRole
    content: str
    created_at: datetime
    citations: list[CitationResponse] = []
    proposed_tasks: list[ProposedTaskResponse] = []

    @model_validator(mode="after")
    def _never_an_empty_reply(self) -> Self:
        # An assistant reply may have empty content only when it proposes tasks.
        if self.role is ChatRole.ASSISTANT and not self.content.strip() and not self.proposed_tasks:
            self.content = EMPTY_REPLY_FALLBACK
        return self


class ChatSendResponse(BaseModel):
    conversation_id: UUID
    reply: ChatMessageResponse

    @model_validator(mode="after")
    def _reply_is_from_the_assistant(self) -> Self:
        # The app rejects any other role (it would show the student's own words as the answer).
        if self.reply.role is not ChatRole.ASSISTANT:
            raise ValueError("chat/messages must reply with an assistant message")
        return self
