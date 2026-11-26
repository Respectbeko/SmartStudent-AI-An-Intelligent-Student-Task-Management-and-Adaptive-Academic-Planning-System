"""Safe upstream failures.

The AI service talks to two upstreams: Ollama (the local model) and the
backend's MCP server. Both can be down, slow, or answer badly. Endpoints map
these exceptions to a controlled 503 whose detail is safe to show to a
student; the underlying exception is kept as ``__cause__`` for the logs and
is never echoed in the response.
"""


AI_UNAVAILABLE = (
    "The AI assistant isn't available right now. "
    "Please try again in a moment."
)

MCP_UNAVAILABLE = (
    "Your task list isn't available right now. "
    "Please try again in a moment."
)


class UpstreamServiceError(Exception):
    """Base class for an upstream failure that becomes a 503."""

    detail = AI_UNAVAILABLE


class OllamaUnavailableError(UpstreamServiceError):
    """Ollama refused the connection, timed out, or returned an error."""

    detail = AI_UNAVAILABLE


class MCPUnavailableError(UpstreamServiceError):
    """The backend MCP server failed, timed out, or answered invalidly."""

    detail = MCP_UNAVAILABLE
