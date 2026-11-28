"""Documents (Sprint 4, contract "Backend decisions (Sprint 4)").

The internal backend ⇄ AI shape for ingesting a file and deleting its chunks:

    POST /internal/v1/documents   multipart: file, document_id, filename,
                                  content_type
    → 200 {"page_count": 12 | null, "warnings": []}
    → 422 {"error_message": "…"}

    DELETE /internal/v1/documents/{document_id}
    → 204, also for an id that was never ingested

Anything the AI can't read is a `422` with the message the backend shows the
student; anything that fails upstream is a `503`.
"""

from pydantic import BaseModel, Field


class IngestDocumentResponse(BaseModel):
    """What the backend stores for an ingested document."""

    page_count: int | None = None
    warnings: list[str] = Field(default_factory=list)


class DocumentRejection(BaseModel):
    """A `422` body: the student-readable reason."""

    error_message: str


MAX_WARNINGS = 10
WARNING_MAX = 300
ERROR_MESSAGE_MAX = 300