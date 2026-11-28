"""Documents and the RAG pieces built on them (Sprint 4 phase 1).

Phase 1 ingests and deletes: read the file, chunk it, embed it, store it.
Retrieval and answers come later, so nothing here searches yet.

    extract_document()   file bytes   -> text segments with citations
    chunk_document()     segments     -> chunks
    embed_texts()        chunk texts  -> vectors (Ollama)
    store.upsert/delete  chunks       -> ChromaDB on disk

`ingest_document()` runs those steps in order for the endpoint; it is
blocking (file parsing, embeddings, disk), so the endpoint runs it in a
threadpool.
"""

from app.rag import extractors, store
from app.rag.chunker import chunk_document
from app.rag.embeddings import embed_texts
from app.rag.extractors import DocumentParseError, extract_document
from app.rag.models import ChunkRecord, ExtractedDocument, ExtractedSegment
from app.rag.store import (
    delete_document_chunks,
    upsert_document_chunks,
)


# Answers the contract's warning caps: at most 10, 300 characters each.
MAX_WARNINGS = 10
WARNING_MAX = 300


def _warnings(messages: list[str]) -> list[str]:
    return [message.strip()[:WARNING_MAX] for message in messages][:MAX_WARNINGS]


def ingest_document(
    content: bytes,
    content_type: str,
    filename: str,
    student_id: str,
    document_id: str,
) -> tuple[int | None, list[str]]:
    """Read, chunk, embed and store one document.

    Returns what the backend needs: the page count (when the format has one)
    and any warnings. A file that can't be read raises `DocumentParseError`,
    which the endpoint answers as `422 {"error_message": ...}`; a model or
    store failure raises `UpstreamServiceError`, answered as `503`.
    """

    document = extract_document(content, content_type)
    chunks = chunk_document(
        document.segments,
        student_id=student_id,
        document_id=document_id,
        filename=filename,
    )
    embeddings = embed_texts([chunk.text for chunk in chunks])
    upsert_document_chunks(chunks, embeddings)

    return document.page_count, _warnings(document.warnings)


def delete_document(student_id: str, document_id: str) -> None:
    """Drop one document's chunks for one student."""

    delete_document_chunks(student_id, document_id)


__all__ = [
    "ChunkRecord",
    "DocumentParseError",
    "ExtractedDocument",
    "ExtractedSegment",
    "delete_document",
    "delete_document_chunks",
    "extract_document",
    "extractors",
    "ingest_document",
    "store",
    "upsert_document_chunks",
]