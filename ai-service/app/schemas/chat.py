from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.common import TimeContextModel
from app.schemas.documents import Citation
from app.schemas.proposal import TaskProposal


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class ChatRequest(TimeContextModel):
    student_id: str
    conversation_id: str
    message: str
    history: list[ChatMessage] = Field(default_factory=list)
    document_ids: list[str] | None = None


class ChatResponse(BaseModel):
    content: str
    proposals: list[TaskProposal] = Field(default_factory=list)
    # What a document-grounded answer rests on (Sprint 4); the same shape as
    # `ask`'s citations.
    citations: list[Citation] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
