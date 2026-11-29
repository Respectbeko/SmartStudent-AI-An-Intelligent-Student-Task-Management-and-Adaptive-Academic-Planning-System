"""Embedding chunk texts through Ollama.

Embeddings run in batches: one document is a few hundred chunks, and one call
per batch keeps a request from growing without a bound and lets a progress
answer within `EMBEDDING_TIMEOUT_SECONDS`.

Every failure becomes an `UpstreamServiceError`, so the endpoint answers the
student-readable 503 the backend already expects. The model's output is never
logged.
"""

import logging

import httpx
from ollama import Client, ResponseError

from app import config
from app.errors import UpstreamServiceError


logger = logging.getLogger(__name__)

# Chunks per `embed` call: enough to be useful, small enough to stay quick.
BATCH_SIZE = 32


def _client(timeout: float | None = None) -> Client:
    return Client(
        host=config.OLLAMA_BASE_URL,
        timeout=timeout or config.EMBEDDING_TIMEOUT_SECONDS,
    )


def _embed_batch(client: Client, texts: list[str]) -> list[list[float]]:
    try:
        response = client.embed(
            model=config.EMBEDDING_MODEL,
            input=texts,
        )
    except ResponseError as error:
        logger.warning(
            "Embedding model answered an error (status=%s).",
            getattr(error, "status_code", "unknown"),
        )
        raise UpstreamServiceError() from error
    except ConnectionError as error:
        logger.warning("Ollama is unreachable for embeddings.")
        raise UpstreamServiceError() from error
    except httpx.TimeoutException as error:
        logger.warning("Embedding request timed out.")
        raise UpstreamServiceError() from error
    except httpx.HTTPError as error:
        logger.warning(
            "Embedding request failed (%s).",
            type(error).__name__,
        )
        raise UpstreamServiceError() from error

    embeddings = getattr(response, "embeddings", None)

    if not isinstance(embeddings, list) or len(embeddings) != len(texts):
        logger.warning("Embedding answer had the wrong shape.")
        raise UpstreamServiceError()

    vectors = []

    for embedding in embeddings:
        if not isinstance(embedding, list) or not embedding:
            logger.warning("Embedding answer had no vector.")
            raise UpstreamServiceError()

        if not all(isinstance(value, (int, float)) for value in embedding):
            logger.warning("Embedding vector held a non-number.")
            raise UpstreamServiceError()

        vectors.append([float(value) for value in embedding])

    return vectors


def embed_texts(
    texts: list[str], timeout: float | None = None
) -> list[list[float]]:
    """One vector per text, in the same order.

    An empty list answers an empty list without touching Ollama. Texts are
    embedded as given, so the caller's order is always kept. `timeout` is
    per call and defaults to EMBEDDING_TIMEOUT_SECONDS.
    """

    if not texts:
        return []

    client = _client(timeout)

    try:
        vectors = []
        for start in range(0, len(texts), BATCH_SIZE):
            vectors.extend(
                _embed_batch(client, texts[start : start + BATCH_SIZE])
            )
        return vectors
    finally:
        # One client per document: close its connection.
        close = getattr(client, "close", None)
        if callable(close):
            close()