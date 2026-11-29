from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.common import TimeContextModel
from app.schemas.proposal import TaskProposal


class ExtractTasksRequest(TimeContextModel):
    """One call covers both sources: a message, or a stored document.

    The backend sends `document_id` for a document and `message` for text,
    so exactly one of them is expected.
    """

    model_config = ConfigDict(extra="ignore")

    student_id: str
    message: str | None = None
    document_id: str | None = None

    @model_validator(mode="after")
    def require_a_source(self) -> "ExtractTasksRequest":
        message = self.message.strip() if isinstance(self.message, str) else ""
        document_id = (
            self.document_id.strip()
            if isinstance(self.document_id, str)
            else ""
        )

        if not message and not document_id:
            raise ValueError(
                "Either message or document_id must be given."
            )

        return self


class ExtractTasksResponse(BaseModel):
    proposals: list[TaskProposal] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
