"""Bounded, safe handling of the conversation history the backend sends.

The backend sends the conversation's previous messages, oldest first. The AI
service stores nothing itself, so this module only normalizes what it was
given: it drops malformed entries, caps the number and size of messages, and
removes a trailing copy of the current message so the model never sees it
twice. Task lists in earlier assistant turns are rewritten as a read-only
note, so the model doesn't copy them (see `_describe_task_lists`).
"""

import re
from typing import Any

MAX_HISTORY_MESSAGES = 10
MAX_HISTORY_MESSAGE_CHARS = 2_000

VALID_ROLES = {"user", "assistant"}

# First line of a task list built by format_task_list (chat_orchestrator).
_TASK_LIST_HEAD = re.compile(
    r"^(?:You have \d+ (?:unfinished )?task\(s\)(?:\. The first \d+)?:"
    r"|Your (?:unfinished )?task\(s\) \(only your first \d+ tasks were checked\):)$"
)


def _describe_task_lists(content: str) -> str:
    """Rewrite task lists in an assistant turn as a read-only note.

    qwen2.5:3b treats an earlier "You have 1 task(s):\\n- ..." reply as a
    pattern: extraction then returns nothing for a new task ("The physics
    report is due Wednesday"), and the generated reply copies the list and
    claims it was updated. The note keeps the tasks for questions such as
    "Which one should I start with?" without that template look.
    """

    paragraphs = content.split("\n\n")

    for index, paragraph in enumerate(paragraphs):
        lines = paragraph.split("\n")
        items = [line[2:].strip() for line in lines[1:] if line.startswith("- ")]

        if not _TASK_LIST_HEAD.match(lines[0].strip()) or not items:
            continue

        tasks = "; ".join(item.replace(" — Due ", ", due ") for item in items)
        paragraphs[index] = (
            "(The app showed the student their saved tasks here, read only: "
            f"{tasks}.)"
        )

    return "\n\n".join(paragraphs)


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

        if role == "assistant":
            content = _describe_task_lists(content)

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
