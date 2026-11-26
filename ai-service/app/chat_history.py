"""Bounded, safe handling of the conversation history the backend sends.

The backend sends the conversation's previous messages, oldest first. The AI
service stores nothing itself, so this module only normalizes what it was
given: it drops malformed entries, caps the number and size of messages, and
removes a trailing copy of the current message so the model never sees it
twice.
"""

from typing import Any

MAX_HISTORY_MESSAGES = 10
MAX_HISTORY_MESSAGE_CHARS = 2_000

VALID_ROLES = {"user", "assistant"}


def _role_and_content(message: Any) -> tuple[Any, Any]:
    if isinstance(message, dict):
        return message.get("role"), message.get("content")
    return getattr(message, "role", None), getattr(message, "content", None)


def prepare_history(
    history: Any,
    current_message: str | None = None,
) -> list[dict[str, str]]:
    """Return the history as bounded chat messages, oldest first.

    The result contains only ``{"role", "content"}`` items, so callers can
    pass it straight to Ollama. ``current_message`` is removed if the caller
    accidentally included it as the last user turn.
    """

    if not history:
        return []

    try:
        recent = list(history)[-MAX_HISTORY_MESSAGES:]
    except TypeError:
        return []

    prepared: list[dict[str, str]] = []

    for message in recent:
        role, content = _role_and_content(message)

        if role not in VALID_ROLES or not isinstance(content, str):
            continue

        content = content.strip()

        if not content:
            continue

        prepared.append(
            {
                "role": role,
                "content": content[:MAX_HISTORY_MESSAGE_CHARS],
            }
        )

    if current_message is not None and prepared:
        current = " ".join(current_message.split()).casefold()
        last = prepared[-1]

        if (
            last["role"] == "user"
            and " ".join(last["content"].split()).casefold() == current
        ):
            prepared.pop()

    return prepared
