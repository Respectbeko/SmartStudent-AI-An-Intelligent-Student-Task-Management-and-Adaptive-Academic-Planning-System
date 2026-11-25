from datetime import date, datetime
from typing import Annotated, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.models import TaskCategory, TaskPriority
from app.schemas.task import TaskFields

CONFIRM_MAX = 50
# Not in the contract yet: a generous cap for pasted text (e.g. a syllabus).
EXTRACT_TEXT_MAX = 20_000


class ProposedTaskResponse(BaseModel):
    """ProposedTask: a task the AI suggests. `id` is a proposal id, not a task id."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    description: str | None
    course: str | None
    due_at: datetime | None
    due_date_only: bool
    due_date: date | None
    priority: TaskPriority
    category: TaskCategory
    source_document_id: UUID | None
    evidence: str | None
    expires_at: datetime


class ConfirmedProposal(TaskFields):
    """One accepted proposal with the student's (possibly edited) fields.

    The saved task gets these values, not the AI's originals. `category` left
    out keeps the proposal's category.
    """

    proposal_id: UUID
    category: TaskCategory | None = None


class ConfirmProposalsRequest(BaseModel):
    """POST tasks/proposals/confirm. All or nothing."""

    tasks: list[ConfirmedProposal] = Field(min_length=1, max_length=CONFIRM_MAX)

    @model_validator(mode="after")
    def _each_proposal_once(self) -> Self:
        ids = [task.proposal_id for task in self.tasks]
        if len(ids) != len(set(ids)):
            raise ValueError("Each suggested task can be added only once.")
        return self


class TaskExtractRequest(BaseModel):
    """POST tasks/extract: exactly one of document_id or text.

    The contract's names, as proposed on issue #3 (not `message` → `proposals`).
    """

    document_id: UUID | None = None
    text: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=EXTRACT_TEXT_MAX)]
        | None
    ) = None

    @model_validator(mode="after")
    def _exactly_one_source(self) -> Self:
        if (self.document_id is None) == (self.text is None):
            raise ValueError("Send either a document or a text to look for tasks in.")
        return self


class TaskExtractResponse(BaseModel):
    """Saves nothing: the student confirms through tasks/proposals/confirm."""

    proposed_tasks: list[ProposedTaskResponse] = []
    # v0.4: student-readable notes, e.g. "No deadline found for 2 tasks".
    warnings: list[str] = []
