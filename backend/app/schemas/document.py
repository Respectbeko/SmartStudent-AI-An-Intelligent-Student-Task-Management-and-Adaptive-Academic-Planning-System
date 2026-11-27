"""Documents and the academic assistant (contract "Documents and academic
assistant", Sprint 4; the app's DocumentDtos.kt)."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.models import DocumentStatus
from app.schemas.chat import DOCUMENT_IDS_MAX, CitationResponse

QUESTION_MAX = 2000


class DocumentResponse(BaseModel):
    """Document. The stored file's path and size are never sent."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    filename: str
    content_type: str
    status: DocumentStatus
    page_count: int | None
    error_message: str | None
    uploaded_at: datetime


class AskRequest(BaseModel):
    """POST assistant/ask. `document_ids` null: all of the student's ready documents."""

    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=QUESTION_MAX)]
    document_ids: Annotated[list[UUID], Field(max_length=DOCUMENT_IDS_MAX)] | None = None


class AnswerResponse(BaseModel):
    """Answer. `insufficient_evidence` is a normal 200, with `answer` null."""

    status: Literal["answered", "insufficient_evidence"]
    answer: str | None
    citations: list[CitationResponse] = []
