"""Splitting a document's segments into chunks for embedding.

The chunker keeps structure: a chunk never spans two segments, so it carries
one `page`, one `location` and one `heading`, which is what a citation needs.
Segments longer than the target size are cut on whitespace, and the tail of
each piece is repeated at the start of the next, so a sentence that straddles
the cut is still found in both chunks.
"""

from app.config import CHUNK_OVERLAP_TOKENS, CHUNK_SIZE_TOKENS
from app.rag.models import ChunkRecord, ExtractedSegment


# Good enough for English prose; the embedding model is not exact about it.
CHARS_PER_TOKEN = 4


def _targets() -> tuple[int, int]:
    """The target chunk size and overlap, in characters."""

    size = max(CHUNK_SIZE_TOKENS, 1) * CHARS_PER_TOKEN
    overlap = max(min(CHUNK_OVERLAP_TOKENS, CHUNK_SIZE_TOKENS - 1), 0)
    return size, overlap * CHARS_PER_TOKEN


def _pieces(segment: ExtractedSegment) -> list[str]:
    """The segment's text in chunks of about the target size."""

    size, overlap = _targets()
    parts = _split_on_words(segment.text, size)

    if len(parts) < 2 or overlap <= 0:
        return parts

    overlapped = []

    for index, part in enumerate(parts):
        if index == 0:
            overlapped.append(part)
            continue

        # Carry the previous piece's tail over, cut back to a whole word.
        carry = parts[index - 1][-overlap:]
        trimmed = carry.split(" ", 1)[1] if " " in carry else ""
        overlapped.append(f"{trimmed} {part}" if trimmed else part)

    return overlapped


def _split_on_words(text: str, limit: int) -> list[str]:
    """The text in pieces of at most `limit` characters, cut on whitespace."""

    words = text.split(" ")
    pieces: list[str] = []
    current: list[str] = []
    length = 0

    for word in words:
        extra = len(word) if not current else len(word) + 1

        if current and length + extra > limit:
            pieces.append(" ".join(current))
            current = [word]
            length = len(word)
            continue

        current.append(word)
        length += extra

    if current:
        pieces.append(" ".join(current))

    return [piece for piece in pieces if piece.strip()]


def chunk_document(
    segments: list[ExtractedSegment],
    student_id: str,
    document_id: str,
    filename: str,
) -> list[ChunkRecord]:
    """Every segment of a document as chunks, in document order.

    The chunk ids are numbered over the whole document and carry the student,
    so re-ingesting a document replaces exactly the same ids and two
    students' chunks never share one.
    """

    chunks: list[ChunkRecord] = []

    for segment in segments:
        for text in _pieces(segment):
            if not text.strip():
                continue

            chunks.append(
                ChunkRecord(
                    chunk_id=f"{student_id}:{document_id}:{len(chunks):06d}",
                    student_id=student_id,
                    document_id=document_id,
                    filename=filename,
                    page=segment.page,
                    location=segment.location,
                    content_type=segment.content_type,
                    heading=segment.heading,
                    text=text,
                )
            )

    return chunks