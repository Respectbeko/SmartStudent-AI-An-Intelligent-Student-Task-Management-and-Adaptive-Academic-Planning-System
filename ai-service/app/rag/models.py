"""The shapes a document travels through: extraction, chunks, storage.

Everything here is plain data: the extractors fill `ExtractedDocument`, the
chunker turns its segments into `ChunkRecord`s, and the store persists those.
Keeping them here means the FastAPI layer only sees what it needs to answer
the backend with.
"""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class ExtractedSegment:
    """One readable piece of a document, with where it came from.

    `page` is 1-based for PDFs and None for DOCX, XLSX and images; `location`
    is what the student sees next to a citation.
    """

    text: str
    page: int | None
    location: str
    content_type: str = "text"
    heading: str | None = None


@dataclass(frozen=True)
class ExtractedDocument:
    """Everything one document holds, plus page count and warnings."""

    page_count: int | None
    segments: list[ExtractedSegment] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class RetrievedChunk:
    """One chunk that came back from a search, with its citation fields.

    `distance` is how far the chunk is from the question (cosine: 0 is the
    same), so the caller can drop the ones that are merely related.
    """

    chunk_id: str
    document_id: str
    filename: str
    page: int | None
    location: str
    text: str
    distance: float | None = None


@dataclass(frozen=True)
class ChunkRecord:
    """One stored chunk: the searchable text plus its citation fields.

    `student_id` and `document_id` are metadata as well as the tenant filter,
    so a search can never reach another student's chunks.
    """

    chunk_id: str
    student_id: str
    document_id: str
    filename: str
    page: int | None
    location: str
    content_type: str
    heading: str | None
    text: str

    def metadata(self) -> dict:
        """ChromaDB metadata. `page` is left out when it has no value:
        ChromaDB rejects None in metadata."""

        metadata = {
            "student_id": self.student_id,
            "document_id": self.document_id,
            "filename": self.filename,
            "location": self.location,
            "content_type": self.content_type,
            "heading": self.heading or "",
        }

        if self.page is not None:
            metadata["page"] = int(self.page)

        return metadata