"""The document chunks on disk: ChromaDB.

One persistent collection holds every student's chunks, and every read or
write filters by `student_id` *and* `document_id`, so a search can never
reach another student's documents. Chunk ids are
``"{document_id}:{number}"``, because document ids are unique and a
re-ingest must replace exactly the same ids.

ChromaDB rejects `None` in metadata, so a chunk without a page simply leaves
the `page` key out; `ChunkRecord.metadata()` does that.
"""

import logging

import chromadb

from app import config
from app.errors import UpstreamServiceError
from app.rag.models import ChunkRecord


logger = logging.getLogger(__name__)

COLLECTION_NAME = "smartstudent_documents"

# One client per directory: ChromaDB opens its database on construction.
_clients: dict[str, chromadb.ClientAPI] = {}


def _client() -> chromadb.ClientAPI:
    """A persistent client for the configured directory."""

    path = config.CHROMA_PERSIST_DIR

    client = _clients.get(path)

    if client is None:
        try:
            client = chromadb.PersistentClient(path=path)
        except Exception as error:
            logger.warning(
                "ChromaDB could not be opened (%s).",
                type(error).__name__,
            )
            raise UpstreamServiceError() from error

        _clients[path] = client

    return client


def _collection() -> chromadb.Collection:
    """The shared collection, cosine distance as the embedding models expect."""

    try:
        return _client().get_or_create_collection(
            COLLECTION_NAME,
            metadata={"hnsw:space": "cosine"},
        )
    except Exception as error:
        logger.warning(
            "ChromaDB collection failed (%s).",
            type(error).__name__,
        )
        raise UpstreamServiceError() from error


def _where(student_id: str, document_id: str) -> dict:
    """The tenant filter: one student's one document."""

    return {
        "$and": [
            {"student_id": student_id},
            {"document_id": document_id},
        ]
    }


def reset_client() -> None:
    """Drop the cached clients, so the next call opens the current path."""

    _clients.clear()


def upsert_document_chunks(
    chunks: list[ChunkRecord],
    embeddings: list[list[float]],
) -> None:
    """Replace one document's chunks.

    The document's old chunks are deleted first, so re-ingesting a changed
    file never leaves the previous version behind.
    """

    if len(chunks) != len(embeddings):
        logger.warning("Chunk and embedding counts differ.")
        raise UpstreamServiceError()

    try:
        collection = _collection()

        if not chunks:
            return

        collection.delete(
            where=_where(chunks[0].student_id, chunks[0].document_id)
        )
        collection.upsert(
            ids=[chunk.chunk_id for chunk in chunks],
            embeddings=embeddings,
            documents=[chunk.text for chunk in chunks],
            metadatas=[chunk.metadata() for chunk in chunks],
        )
    except UpstreamServiceError:
        raise
    except Exception as error:
        logger.warning(
            "ChromaDB upsert failed (%s).",
            type(error).__name__,
        )
        raise UpstreamServiceError() from error


def delete_document_chunks(student_id: str, document_id: str) -> None:
    """Delete one document's chunks for one student.

    Safe to call for a document that was never ingested: ChromaDB simply
    answers that nothing matched.
    """

    try:
        _collection().delete(where=_where(student_id, document_id))
    except UpstreamServiceError:
        raise
    except Exception as error:
        logger.warning(
            "ChromaDB delete failed (%s).",
            type(error).__name__,
        )
        raise UpstreamServiceError() from error


def count_document_chunks(student_id: str, document_id: str) -> int:
    """How many chunks a document has, for tests and diagnostics."""

    try:
        found = _collection().get(
            where=_where(student_id, document_id),
            include=[],
        )
    except Exception as error:
        logger.warning(
            "ChromaDB read failed (%s).",
            type(error).__name__,
        )
        raise UpstreamServiceError() from error

    return len(found.get("ids", []))