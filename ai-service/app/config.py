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