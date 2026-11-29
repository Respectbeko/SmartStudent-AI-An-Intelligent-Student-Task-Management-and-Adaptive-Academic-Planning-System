import os

from dotenv import load_dotenv

load_dotenv()


def _env_seconds(name: str, default: float) -> float:
    """A positive timeout in seconds, falling back to `default` if invalid."""

    try:
        value = float(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default

    return value if value > 0 else default


def _env_int(name: str, default: int) -> int:
    """A positive whole number, falling back to `default` if invalid."""

    try:
        value = int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default

    return value if value > 0 else default


def _env_float(name: str, default: float) -> float:
    """A positive distance-like number, falling back to `default`."""

    try:
        value = float(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default

    return value if value > 0 else default


OLLAMA_BASE_URL = os.getenv(
    "OLLAMA_BASE_URL",
    "http://127.0.0.1:11434"
)

OLLAMA_MODEL = os.getenv(
    "OLLAMA_MODEL",
    "qwen2.5:3b"
)

# The backend gives up after 75 seconds, so a model call must fail first.
OLLAMA_TIMEOUT_SECONDS = _env_seconds("OLLAMA_TIMEOUT_SECONDS", 60.0)

# All model calls of one chat message together (extraction, then maybe a
# reply) must also finish before the backend's 75 seconds.
CHAT_TIME_BUDGET_SECONDS = _env_seconds("CHAT_TIME_BUDGET_SECONDS", 65.0)

# A reply call is only started with at least this much of the budget left;
# otherwise the short fallback text is used.
CHAT_REPLY_MIN_SECONDS = _env_seconds("CHAT_REPLY_MIN_SECONDS", 15.0)

INTERNAL_API_KEY = os.getenv("INTERNAL_API_KEY")

BACKEND_MCP_URL = os.getenv(
    "BACKEND_MCP_URL",
    "http://127.0.0.1:8000/internal/v1/mcp"
)

# A read-only task lookup should be much faster than a model call.
MCP_TIMEOUT_SECONDS = _env_seconds("MCP_TIMEOUT_SECONDS", 10.0)

# Planning advice (Sprint 3) must finish before the backend's 60 seconds,
# so the model call has to fail first.
PLAN_ADVICE_TIMEOUT_SECONDS = _env_seconds("PLAN_ADVICE_TIMEOUT_SECONDS", 50.0)

# --- Documents (Sprint 4, contract "Backend decisions (Sprint 4)") ---------

# Embeddings go through Ollama, so the model is pulled once on every machine:
# `ollama pull nomic-embed-text`.
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "nomic-embed-text")

# ChromaDB keeps the document chunks on disk, next to the service.
CHROMA_PERSIST_DIR = os.getenv("CHROMA_PERSIST_DIR", "./data/chroma")

# One embedding call per batch; the document is ingested in one job.
EMBEDDING_TIMEOUT_SECONDS = _env_seconds("EMBEDDING_TIMEOUT_SECONDS", 60.0)

# Embedding one question for `ask` or a chat message with documents. It is a
# single short text, so it is quick once the model is loaded (about 2 s);
# loading the model after Ollama starts took about 11 s on the demo laptop.
QUERY_EMBEDDING_TIMEOUT_SECONDS = _env_seconds(
    "QUERY_EMBEDDING_TIMEOUT_SECONDS", 20.0
)

# Finding the chunks and writing the answer of one `ask` together must
# finish before the backend's 75 seconds, like the chat's budget.
ASK_TIME_BUDGET_SECONDS = _env_seconds("ASK_TIME_BUDGET_SECONDS", 65.0)

# Chunking, in tokens (about 4 characters each), with a little overlap so a
# sentence split across two chunks is still found.
CHUNK_SIZE_TOKENS = _env_int("CHUNK_SIZE_TOKENS", 500)
CHUNK_OVERLAP_TOKENS = _env_int("CHUNK_OVERLAP_TOKENS", 100)

# Upload limits the backend already checks, checked again here so a document
# never ends half-ingested: 100 pages (PDF and DOCX) and about 20 megapixels.
MAX_DOCUMENT_PAGES = _env_int("MAX_DOCUMENT_PAGES", 100)
MAX_IMAGE_PIXELS = _env_int("MAX_IMAGE_PIXELS", 20_000_000)

# Retrieval for document answers: how many chunks to look at, and how far a
# chunk may be from the question and still count as evidence. Cosine
# distance: 0 is the same, 2 is the opposite.
RETRIEVAL_TOP_K = _env_int("RETRIEVAL_TOP_K", 6)
RETRIEVAL_MAX_DISTANCE = _env_float("RETRIEVAL_MAX_DISTANCE", 0.75)