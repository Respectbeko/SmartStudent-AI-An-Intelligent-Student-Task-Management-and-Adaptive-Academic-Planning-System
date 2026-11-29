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


def _where_documents(student_id: str, document_ids: list[str] | None) -> dict:
    """The tenant filter for a search: one student, and only named documents.

    `document_ids` of `None` means every document of the student, an empty
    list means none at all (handled by the caller), and a list of ids is
    restricted to those documents.
    """

    if document_ids is None:
        return {"student_id": student_id}

    return {
        "$and": [
            {"student_id": student_id},
            {"document_id": {"$in": list(document_ids)}},
        ]
    }


def query_document_chunks(
    student_id: str,
    query_embedding: list[float],
    document_ids: list[str] | None = None,
    top_k: int = 6,
) -> list[dict]:
    """The chunks nearest a question, closest first.

    The filter always carries the student, so a search never reaches another
    student's documents. An empty `document_ids` list is a search for
    nothing, answered without touching ChromaDB.
    """

    if document_ids is not None and not document_ids:
        return []

    try:
        found = _collection().query(
            query_embeddings=[query_embedding],
            n_results=max(top_k, 1),
            where=_where_documents(student_id, document_ids),
            include=["documents", "metadatas", "distances"],
        )
    except UpstreamServiceError:
        raise
    except Exception as error:
        logger.warning(
            "ChromaDB search failed (%s).",
            type(error).__name__,
        )
        raise UpstreamServiceError() from error

    ids = (found.get("ids") or [[]])[0]
    documents = (found.get("documents") or [[]])[0]
    metadatas = (found.get("metadatas") or [[]])[0]
    distances = (found.get("distances") or [[]])[0]

    hits = []

    for index, chunk_id in enumerate(ids):
        metadata = metadatas[index] if index < len(metadatas) else {}
        distance = distances[index] if index < len(distances) else None

        if not isinstance(metadata, dict):
            continue

        hits.append(
            {
                "chunk_id": chunk_id,
                "text": documents[index] if index < len(documents) else "",
                "metadata": metadata,
                "distance": distance,
            }
        )

    return hits


def get_document_chunks(
    student_id: str,
    document_id: str,
    limit: int = 30,
) -> list[ChunkRecord]:
    """Every stored chunk of one document, in document order.

    Used for extracting tasks from a document, where the order the text was
    read in matters. Chunk ids end in a six-digit counter, so sorting by id
    restores that order.
    """

    try:
        found = _collection().get(
            where=_where(student_id, document_id),
            limit=max(limit, 1),
            include=["documents", "metadatas"],
        )
    except UpstreamServiceError:
        raise
    except Exception as error:
        logger.warning(
            "ChromaDB read failed (%s).",
            type(error).__name__,
        )
        raise UpstreamServiceError() from error

    chunks = [
        _record(chunk_id, found["documents"][index], metadata)
        for index, (chunk_id, metadata) in enumerate(
            zip(found.get("ids") or [], found.get("metadatas") or [])
        )
        if isinstance(metadata, dict)
    ]

    return sorted(chunks, key=lambda chunk: chunk.chunk_id)


def _record(chunk_id: str, text: str, metadata: dict) -> ChunkRecord:
    """A stored chunk as the dataclass the chunker wrote."""

    page = metadata.get("page")

    return ChunkRecord(
        chunk_id=chunk_id,
        student_id=metadata.get("student_id", ""),
        document_id=metadata.get("document_id", ""),
        filename=metadata.get("filename", ""),
        page=int(page) if isinstance(page, int) and not isinstance(page, bool) else None,
        location=metadata.get("location", ""),
        content_type=metadata.get("content_type", "text"),
        heading=metadata.get("heading") or None,
        text=text or "",
    )