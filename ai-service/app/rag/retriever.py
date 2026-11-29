"""Finding the chunks a question is about (Sprint 4 phase 2).

The question is embedded with the same model as the chunks, the store is
searched inside the documents the backend named, and anything farther than
`RETRIEVAL_MAX_DISTANCE` is dropped: a chunk that is merely in the same
neighbourhood is not evidence, and answering from it invents an answer.

What comes back carries the citation fields, so the caller never has to look
in the store again.
"""

import logging

from app import config
from app.rag.embeddings import embed_texts
from app.rag.models import RetrievedChunk
from app.rag.store import query_document_chunks


logger = logging.getLogger(__name__)

# A snippet must be short enough to sit in a citation.
SNIPPET_MAX = 400


def retrieve_relevant_chunks(
    student_id: str,
    query: str,
    document_ids: list[str] | None = None,
    top_k: int | None = None,
    timeout: float | None = None,
) -> list[RetrievedChunk]:
    """The chunks that answer `query`, closest first.

    An empty list of `document_ids` means the student's documents are not in
    play, so nothing is searched and nothing is answered from. Embedding the
    query waits at most `timeout`, never longer than
    QUERY_EMBEDDING_TIMEOUT_SECONDS.
    """

    if not query or not query.strip():
        return []

    # An explicit empty list: no documents to answer from.
    if document_ids is not None and not document_ids:
        return []

    limit = top_k if top_k is not None else config.RETRIEVAL_TOP_K

    limit_seconds = config.QUERY_EMBEDDING_TIMEOUT_SECONDS

    if timeout is not None:
        # At least a second: a zero timeout would mean "use the default".
        limit_seconds = max(1.0, min(limit_seconds, timeout))

    vectors = embed_texts([query.strip()], timeout=limit_seconds)

    if not vectors:
        return []

    hits = query_document_chunks(
        student_id=student_id,
        query_embedding=vectors[0],
        document_ids=document_ids,
        top_k=limit,
    )

    chunks: list[RetrievedChunk] = []

    for hit in hits:
        distance = hit.get("distance")

        # A hit without a distance can't be judged; it is not evidence.
        if not isinstance(distance, (int, float)):
            continue

        if distance > config.RETRIEVAL_MAX_DISTANCE:
            continue

        metadata = hit["metadata"]

        chunks.append(
            RetrievedChunk(
                chunk_id=hit["chunk_id"],
                document_id=metadata.get("document_id", ""),
                filename=metadata.get("filename", ""),
                page=metadata.get("page"),
                location=metadata.get("location", ""),
                text=hit.get("text") or "",
                distance=float(distance),
            )
        )

    return chunks


def chunk_snippet(text: str) -> str:
    """A chunk's text, cut to what a citation can carry."""

    plain = " ".join(text.split())

    return plain[:SNIPPET_MAX]