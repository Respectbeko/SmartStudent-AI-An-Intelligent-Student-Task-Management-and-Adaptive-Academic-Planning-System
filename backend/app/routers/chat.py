"""AI chat (contract "AI chat", v0.4).

- `POST chat/messages` relays the student's message to the AI service
  (`/internal/v1/chat`, agreed on issue #9) with the conversation's last
  CHAT_HISTORY_MESSAGES messages, and returns the assistant's reply.
- `GET chat/conversations/{id}/messages` returns a conversation, oldest first.

Rules (contract v0.4):
- A conversation expires after CHAT_CONVERSATION_TTL_DAYS without a message;
  an unknown, malformed, expired or another student's id is `404`, and the app
  starts a new conversation.
- Nothing is stored unless the AI answered: on any AI failure the answer is
  `503` and neither the message nor a new conversation is saved, so Retry
  sends it again cleanly.
- `client_message_id`: a repeat of a message that was already answered gets
  the stored reply (`200`) without a second AI call, also if both attempts
  arrive at once.
- Proposed tasks in a reply are stored like `tasks/extract` proposals (24 h)
  and become tasks only through `tasks/proposals/confirm`.
- Documents (Sprint 4, decisions 6 and 7): `document_ids` must be the
  student's `ready` documents (`404`/`409`); null means all of them. The AI
  always gets that explicit list, and the reply's citations are checked
  against it (and against what is still ready when the AI answers) before
  they are stored with the reply.
"""

import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.ai_client import AI, AIServiceError, ChatTurn
from app.clock import AppClock
from app.config import Settings
from app.database import DbSession
from app.documents import as_sources, ready_documents, still_ready
from app.models import ChatCitation, ChatMessage, ChatRole, Conversation, ProposedTask, Student
from app.routers.tasks import new_proposal
from app.schemas import ChatMessageResponse, ChatSendRequest, ChatSendResponse
from app.schemas.chat import EMPTY_REPLY_FALLBACK
from app.security import AppSettings, CurrentStudent
from app.timezones import RequestZone

router = APIRouter(prefix="/chat", tags=["Chat"])

CONVERSATION_NOT_FOUND = "This conversation is no longer available. Your message will start a new one."
ONE_AT_A_TIME = "Another message in this conversation is still being answered. Try again in a moment."


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _live_conversation(
    db: DbSession, student: Student, raw_id: str, settings: Settings, now: datetime
) -> Conversation:
    try:
        parsed = uuid.UUID(raw_id)
    except ValueError:
        parsed = None
    conversation = None
    if parsed is not None:
        conversation = db.scalar(
            select(Conversation).where(Conversation.id == parsed, Conversation.student_id == student.id)
        )
    expired_before = now - timedelta(days=settings.CHAT_CONVERSATION_TTL_DAYS)
    if conversation is None or conversation.last_message_at <= expired_before:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=CONVERSATION_NOT_FOUND)
    return conversation


_REPLY_PARTS = (selectinload(ChatMessage.proposed_tasks), selectinload(ChatMessage.citations))


def _proposal_summary(proposal: ProposedTask) -> str:
    if proposal.due_date_only and proposal.due_date is not None:
        return f"{proposal.title} (due {proposal.due_date.isoformat()})"
    if proposal.due_at is not None:
        due = proposal.due_at.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
        return f"{proposal.title} (due {due})"
    return f"{proposal.title} (no deadline)"


def _history_turn(message: ChatMessage) -> ChatTurn:
    """One earlier message for the AI. A reply's proposals are listed after its
    text, so the AI knows what it suggested, also for a reply that only
    proposed tasks and has no text of its own."""
    content = message.content
    if message.role is ChatRole.ASSISTANT and message.proposed_tasks:
        listed = "Suggested tasks: " + "; ".join(_proposal_summary(p) for p in message.proposed_tasks) + "."
        content = f"{content}\n\n{listed}" if content else listed
    return ChatTurn(role=message.role.value, content=content)


def _stored_reply(db: DbSession, student_id: uuid.UUID, client_message_id: uuid.UUID) -> ChatSendResponse | None:
    """The reply already given to the message with this client id, if any."""
    sent = db.scalar(
        select(ChatMessage).where(
            ChatMessage.student_id == student_id,
            ChatMessage.client_message_id == client_message_id,
        )
    )
    if sent is None:
        return None
    reply = db.scalar(
        select(ChatMessage)
        .where(ChatMessage.conversation_id == sent.conversation_id, ChatMessage.position == sent.position + 1)
        .options(*_REPLY_PARTS)
    )
    if reply is None:  # can't happen: a message and its reply are stored together
        return None
    return ChatSendResponse(conversation_id=sent.conversation_id, reply=ChatMessageResponse.model_validate(reply))


@router.post("/messages", response_model=ChatSendResponse)
def send_message(
    payload: ChatSendRequest,
    zone: RequestZone,
    student: CurrentStudent,
    db: DbSession,
    ai: AI,
    settings: AppSettings,
    clock: AppClock,
) -> ChatSendResponse:
    student_id = student.id
    if payload.client_message_id is not None:
        stored = _stored_reply(db, student_id, payload.client_message_id)
        if stored is not None:
            return stored

    now = _now()
    conversation = (
        _live_conversation(db, student, payload.conversation_id, settings, now)
        if payload.conversation_id is not None
        else None
    )
    # The documents the AI may search: always an explicit list (decision 7).
    sources = as_sources(ready_documents(db, student_id, payload.document_ids, clock(), settings))

    conversation_id = conversation.id if conversation is not None else uuid.uuid4()
    history: list[ChatTurn] = []
    position = 0
    if conversation is not None:
        last = db.scalar(
            select(func.max(ChatMessage.position)).where(ChatMessage.conversation_id == conversation_id)
        )
        position = 0 if last is None else last + 1
        if settings.CHAT_HISTORY_MESSAGES:
            recent = db.scalars(
                select(ChatMessage)
                .where(ChatMessage.conversation_id == conversation_id)
                .order_by(ChatMessage.position.desc())
                .limit(settings.CHAT_HISTORY_MESSAGES)
                .options(selectinload(ChatMessage.proposed_tasks))
            ).all()
            history = [_history_turn(m) for m in reversed(recent)]

    # End the read transaction so no database connection is held while the AI
    # works, which can take over a minute.
    db.commit()
    try:
        answer = ai.chat(
            student_id=student_id,
            conversation_id=conversation_id,
            message=payload.message,
            history=history,
            documents=sources,
            zone=zone,
        )
    except AIServiceError as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(error)) from None

    # A document deleted while the AI answered must not come back.
    alive = {source.id for source in still_ready(db, student_id, sources)} if answer.citations else set()
    citations = [citation for citation in answer.citations if citation.document_id in alive]

    now = _now()
    try:
        if conversation is None:
            db.add(Conversation(id=conversation_id, student_id=student_id, created_at=now, last_message_at=now))
        else:
            current = db.get(Conversation, conversation_id)
            if current is None:  # deleted while the AI was answering
                raise HTTPException(status.HTTP_404_NOT_FOUND, detail=CONVERSATION_NOT_FOUND)
            current.last_message_at = now
        sent = ChatMessage(
            conversation_id=conversation_id,
            student_id=student_id,
            position=position,
            role=ChatRole.USER,
            content=payload.message,
            client_message_id=payload.client_message_id,
            created_at=now,
        )
        reply = ChatMessage(
            conversation_id=conversation_id,
            student_id=student_id,
            position=position + 1,
            role=ChatRole.ASSISTANT,
            # Empty only when the reply proposes tasks (contract v0.4).
            content=answer.content or ("" if answer.tasks else EMPTY_REPLY_FALLBACK),
            created_at=now,
        )
        reply.citations = [
            ChatCitation(
                position=index,
                document_id=citation.document_id,
                document_name=citation.document_name,
                page=citation.page,
                location=citation.location,
                excerpt=citation.excerpt,
            )
            for index, citation in enumerate(citations)
        ]
        db.add_all([sent, reply])
        db.flush()
        expires_at = now + timedelta(hours=settings.PROPOSAL_TTL_HOURS)
        for index, found in enumerate(answer.tasks):
            proposal = new_proposal(student_id, found, expires_at)
            proposal.chat_message_id = reply.id
            # Keeps the AI's order when the reply's proposals are read back.
            proposal.created_at = now + timedelta(microseconds=index)
            db.add(proposal)
        db.commit()
    except IntegrityError:
        db.rollback()
        # The same message was answered at the same time (same client id): return that reply.
        if payload.client_message_id is not None:
            stored = _stored_reply(db, student_id, payload.client_message_id)
            if stored is not None:
                return stored
        # Another message took this place in the conversation.
        raise HTTPException(status.HTTP_409_CONFLICT, detail=ONE_AT_A_TIME) from None

    saved = db.scalar(select(ChatMessage).where(ChatMessage.id == reply.id).options(*_REPLY_PARTS))
    return ChatSendResponse(conversation_id=conversation_id, reply=ChatMessageResponse.model_validate(saved))


@router.get("/conversations/{conversation_id}/messages", response_model=list[ChatMessageResponse])
def list_messages(
    conversation_id: str, student: CurrentStudent, db: DbSession, settings: AppSettings
) -> list[ChatMessageResponse]:
    """The conversation's messages, oldest first, with each reply's proposed tasks and citations."""
    conversation = _live_conversation(db, student, conversation_id, settings, _now())
    messages = db.scalars(
        select(ChatMessage)
        .where(ChatMessage.conversation_id == conversation.id)
        .order_by(ChatMessage.position)
        .options(*_REPLY_PARTS)
    ).all()
    return [ChatMessageResponse.model_validate(message) for message in messages]
