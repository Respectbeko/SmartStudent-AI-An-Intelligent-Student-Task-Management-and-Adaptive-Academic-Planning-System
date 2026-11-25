"""Request and response bodies. Names and fields follow docs/api-contract.md (v0.4)."""

from app.schemas.chat import (
    ChatMessageOut,
    ChatRole,
    ChatSendRequest,
    ChatSendResponse,
    CitationOut,
)
from app.schemas.proposal import (
    ConfirmedProposal,
    ConfirmProposalsRequest,
    ProposedTaskOut,
    TaskExtractRequest,
    TaskExtractResponse,
)
from app.schemas.task import TaskCreate, TaskOut, TaskUpdate
from app.schemas.user import LoginRequest, TokenResponse, UserCreate, UserOut

__all__ = [
    "ChatMessageOut",
    "ChatRole",
    "ChatSendRequest",
    "ChatSendResponse",
    "CitationOut",
    "ConfirmProposalsRequest",
    "ConfirmedProposal",
    "LoginRequest",
    "ProposedTaskOut",
    "TaskExtractRequest",
    "TaskExtractResponse",
    "TaskCreate",
    "TaskOut",
    "TaskUpdate",
    "TokenResponse",
    "UserCreate",
    "UserOut",
]
