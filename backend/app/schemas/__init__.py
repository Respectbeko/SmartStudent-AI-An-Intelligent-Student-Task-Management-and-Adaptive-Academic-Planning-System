"""Request and response bodies. Names and fields follow docs/api-contract.md (v0.4, Sprint 3 v0.5)."""

from app.schemas.availability import Availability, AvailabilitySlot, Weekday

from app.schemas.chat import (
    ChatMessageResponse,
    ChatRole,
    ChatSendRequest,
    ChatSendResponse,
    CitationResponse,
)
from app.schemas.proposal import (
    ConfirmedProposal,
    ConfirmProposalsRequest,
    ProposedTaskResponse,
    TaskExtractRequest,
    TaskExtractResponse,
)
from app.schemas.study_plan import (
    JobResponse,
    StudyPlanGenerateRequest,
    StudyPlanResponse,
    StudySessionResponse,
    UnscheduledTaskResponse,
)
from app.schemas.task import TaskCreate, TaskResponse, TaskUpdate
from app.schemas.user import StudentLogin, TokenResponse, StudentCreate, StudentResponse

__all__ = [
    "Availability",
    "AvailabilitySlot",
    "JobResponse",
    "StudyPlanGenerateRequest",
    "StudyPlanResponse",
    "StudySessionResponse",
    "UnscheduledTaskResponse",
    "Weekday",
    "ChatMessageResponse",
    "ChatRole",
    "ChatSendRequest",
    "ChatSendResponse",
    "CitationResponse",
    "ConfirmProposalsRequest",
    "ConfirmedProposal",
    "StudentLogin",
    "ProposedTaskResponse",
    "TaskExtractRequest",
    "TaskExtractResponse",
    "TaskCreate",
    "TaskResponse",
    "TaskUpdate",
    "TokenResponse",
    "StudentCreate",
    "StudentResponse",
]
