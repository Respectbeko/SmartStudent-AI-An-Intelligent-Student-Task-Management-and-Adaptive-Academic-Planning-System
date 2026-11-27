import logging
from collections.abc import Awaitable, Callable
from typing import TypeVar

import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from app.config import (
    BACKEND_MCP_URL,
    INTERNAL_API_KEY,
    MCP_TIMEOUT_SECONDS,
)
from app.errors import MCPUnavailableError


logger = logging.getLogger(__name__)

ALLOWED_TOOLS = {"list_tasks", "get_task", "get_availability"}

T = TypeVar("T")


def _build_headers(student_id: str, timezone: str) -> dict[str, str]:
    """The headers every MCP request carries.

    Identity and time zone are set here, from the backend's request, so the
    model never chooses whose data it reads (issue #9).
    """

    if not INTERNAL_API_KEY:
        raise MCPUnavailableError()

    return {
        "X-Internal-API-Key": INTERNAL_API_KEY,
        "X-Student-ID": student_id,
        "X-Timezone": timezone,
    }


def _validate_task(task: object) -> dict:
    """One task as the backend's `list_tasks`/`get_task` returns it."""

    if not isinstance(task, dict):
        raise MCPUnavailableError()

    title = task.get("title")

    if not isinstance(title, str) or not title.strip():
        raise MCPUnavailableError()

    return task


def validate_task_list(data: object) -> dict:
    """Check the shape of `list_tasks` before it is used or formatted.

    A missing or malformed result is an upstream error, never an empty task
    list: telling a student "you have no tasks" because a response was
    unreadable would be wrong.
    """

    if not isinstance(data, dict):
        raise MCPUnavailableError()

    tasks = data.get("tasks")
    total = data.get("total")

    if not isinstance(tasks, list):
        raise MCPUnavailableError()

    if isinstance(total, bool) or not isinstance(total, int) or total < 0:
        raise MCPUnavailableError()

    for task in tasks:
        _validate_task(task)

    return data


def _validate_time_of_day(value: object) -> str:
    """A local wall-clock time such as "09:00"."""

    if not isinstance(value, str) or not value.strip():
        raise MCPUnavailableError()

    return value


def validate_availability(data: object) -> dict:
    """Check the shape of `get_availability` before it is used.

    The student's weekly free times, or a notice that none are set and the
    default day is used. A malformed answer is an upstream error, never an
    empty free-time list: the planner would otherwise schedule nothing.
    """

    if not isinstance(data, dict):
        raise MCPUnavailableError()

    slots = data.get("slots")

    if not isinstance(slots, list):
        raise MCPUnavailableError()

    for slot in slots:
        if not isinstance(slot, dict):
            raise MCPUnavailableError()

        for field in ("day", "start_time", "end_time"):
            if not isinstance(slot.get(field), str) or not slot[field].strip():
                raise MCPUnavailableError()

    if not isinstance(data.get("uses_default"), bool):
        raise MCPUnavailableError()

    default_day = data.get("default_day")

    if not isinstance(default_day, dict):
        raise MCPUnavailableError()

    for field in ("start_time", "end_time"):
        _validate_time_of_day(default_day.get(field))

    return data


async def _with_session(
    student_id: str,
    timezone: str,
    action: Callable[[ClientSession], Awaitable[T]],
) -> T:
    """Open one MCP session and run `action`, mapping failures to a 503.

    The timeout is explicit: `httpx2`'s default is only five seconds, which a
    cold backend or a slow query can exceed. Logs contain the failure kind
    only, never headers, credentials, or student data.
    """

    headers = _build_headers(student_id, timezone)

    try:
        async with httpx2.AsyncClient(
            headers=headers,
            timeout=MCP_TIMEOUT_SECONDS,
        ) as http_client:
            async with streamable_http_client(
                BACKEND_MCP_URL,
                http_client=http_client,
            ) as (read_stream, write_stream):
                async with ClientSession(
                    read_stream,
                    write_stream,
                ) as session:
                    await session.initialize()
                    return await action(session)
    except MCPUnavailableError:
        raise
    except httpx2.TimeoutException as error:
        logger.warning("MCP request timed out.")
        raise MCPUnavailableError() from error
    except httpx2.HTTPError as error:
        logger.warning(
            "MCP HTTP request failed (%s).",
            type(error).__name__,
        )
        raise MCPUnavailableError() from error
    except Exception as error:
        # Connection refusal, a failed initialize(), and SDK/transport
        # errors all end up here. The type is safe to log; the message is
        # not logged because it can contain request details.
        logger.warning(
            "MCP session failed (%s).",
            type(error).__name__,
        )
        raise MCPUnavailableError() from error


async def list_available_tools(
    student_id: str,
    timezone: str = "UTC",
) -> list[str]:
    """Connect to the backend MCP server and discover its available tools."""

    async def _list(session: ClientSession) -> list[str]:
        result = await session.list_tools()
        tools = getattr(result, "tools", None)

        if not isinstance(tools, list):
            raise MCPUnavailableError()

        return [
            tool.name
            for tool in tools
            if getattr(tool, "name", None) in ALLOWED_TOOLS
        ]

    return await _with_session(student_id, timezone, _list)


async def list_student_tasks(
    student_id: str,
    status: str | None = None,
    course: str | None = None,
    limit: int = 100,
    timezone: str = "UTC",
) -> dict:
    """Retrieve the student's tasks through the backend MCP server."""

    arguments = {"limit": limit}

    if status is not None:
        arguments["status"] = status

    if course is not None:
        arguments["course"] = course

    async def _list_tasks(session: ClientSession) -> dict:
        result = await session.call_tool(
            "list_tasks",
            arguments=arguments,
        )

        if result.is_error:
            logger.warning("MCP list_tasks returned a tool error.")
            raise MCPUnavailableError()

        return validate_task_list(result.structured_content)

    return await _with_session(student_id, timezone, _list_tasks)


async def get_student_task(
    student_id: str,
    task_id: str,
    timezone: str = "UTC",
) -> dict:
    """Retrieve one of the student's tasks through the backend MCP server."""

    async def _get_task(session: ClientSession) -> dict:
        result = await session.call_tool(
            "get_task",
            arguments={"task_id": task_id},
        )

        if result.is_error:
            logger.warning("MCP get_task returned a tool error.")
            raise MCPUnavailableError()

        return _validate_task(result.structured_content)

    return await _with_session(student_id, timezone, _get_task)


async def get_student_availability(
    student_id: str,
    timezone: str = "UTC",
) -> dict:
    """The student's weekly free times through the backend MCP server."""

    async def _get_availability(session: ClientSession) -> dict:
        result = await session.call_tool(
            "get_availability",
            arguments={},
        )

        if result.is_error:
            logger.warning("MCP get_availability returned a tool error.")
            raise MCPUnavailableError()

        return validate_availability(result.structured_content)

    return await _with_session(student_id, timezone, _get_availability)
