"""Documents (Sprint 4, contract "Backend decisions (Sprint 4)").

The internal backend ⇄ AI shape for ingesting a file and deleting its chunks:

    POST /internal/v1/documents   multipart: file, document_id, filename,
                                  content_type
    → 200 {"page_count": 12 | null, "warnings": []}
    → 422 {"error_message": "…"}

    POST /internal/v1/ask         (same headers)
    {"student_id", "question", "document_ids", "timezone", "current_time_utc"}
    → 200 {"status": "answered" | "insufficient_evidence", "answer",
           "citations": [{"document_id", "filename", "page", "location",
                          "excerpt"}], "warnings"}

    DELETE /internal/v1/documents/{document_id}
    → 204, also for an id that was never ingested

Anything the AI can't read is a `422` with the message the backend shows the
student; anything that fails upstream is a `503`.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field

from app.schemas.common import TimeContextModel


# The caps the backend's client keeps (`clean_citations`): an answer's text,
# one excerpt, and the number of citations it takes.
ANSWER_MAX = 20_000
EXCERPT_MAX = 500
SNIPPET_MAX = 400
MAX_CITATIONS = 20

ANSWERED = "answered"
INSUFFICIENT_EVIDENCE = "insufficient_evidence"


class IngestDocumentResponse(BaseModel):
    """What the backend stores for an ingested document."""

    page_count: int | None = None
    warnings: list[str] = Field(default_factory=list)


class Citation(BaseModel):
    """One source an answer rests on.

    The retrieval code works with `snippet`; `excerpt` is published under the
    name the backend's client reads, because `clean_citations` drops a
    citation that has none.
    """

    document_id: str
    filename: str
    page: int | None = None
    location: str
    snippet: str = Field(max_length=SNIPPET_MAX)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def excerpt(self) -> str:
        """The same text under the name the backend's client reads."""

        return self.snippet


class AskRequest(TimeContextModel):
    model_config = ConfigDict(extra="ignore")

    student_id: str
    question: str
    # The documents the backend resolved for this student; None means all.
    document_ids: list[str] | None = None


class AskResponse(BaseModel):
    """A document answer, or an honest admission that there is none."""

    status: Literal["answered", "insufficient_evidence"] = ANSWERED
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class DocumentRejection(BaseModel):
    """A `422` body: the student-readable reason."""

    error_message: str


MAX_WARNINGS = 10
WARNING_MAX = 300
ERROR_MESSAGE_MAX = 300