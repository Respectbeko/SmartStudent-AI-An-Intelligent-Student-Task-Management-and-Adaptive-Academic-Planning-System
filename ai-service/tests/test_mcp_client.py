import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace

import httpx2
import pytest

from app.errors import MCPUnavailableError
from app.mcp import client as mcp_client


STUDENT_ID = "3f8c2a4e-9b1d-4c7e-8a2f-6d5b4c3a2e1f"
TIMEZONE = "Europe/Istanbul"

# Captured at import time, before the autouse fixture below replaces the
# class on the shared httpx2 module, so a test can restore the genuine one.
REAL_ASYNC_CLIENT = httpx2.AsyncClient


class FakeAsyncClient:
    last_kwargs = None
    enter_error = None

    def __init__(self, **kwargs):
        FakeAsyncClient.last_kwargs = kwargs

    async def __aenter__(self):
        if FakeAsyncClient.enter_error is not None:
            raise FakeAsyncClient.enter_error

        return self

    async def __aexit__(self, *args):
        return False


class FakeSession:
    result = None
    initialize_error = None

    def __init__(self, read_stream, write_stream):
        self.calls = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def initialize(self):
        if FakeSession.initialize_error is not None:
            raise FakeSession.initialize_error

    async def call_tool(self, name, arguments):
        self.calls.append((name, arguments))
        return FakeSession.result


@asynccontextmanager
async def fake_streamable_http_client(*args, **kwargs):
    yield (None, None)


@pytest.fixture(autouse=True)
def patch_mcp(monkeypatch):
    monkeypatch.setattr(mcp_client, "INTERNAL_API_KEY", "test-key")
    monkeypatch.setattr(mcp_client, "MCP_TIMEOUT_SECONDS", 7.5)
    monkeypatch.setattr(
        mcp_client.httpx2,
        "AsyncClient",
        FakeAsyncClient,
    )
    monkeypatch.setattr(
        mcp_client,
        "streamable_http_client",
        fake_streamable_http_client,
    )
    monkeypatch.setattr(mcp_client, "ClientSession", FakeSession)

    FakeAsyncClient.last_kwargs = None
    FakeAsyncClient.enter_error = None
    FakeSession.result = None
    FakeSession.initialize_error = None


def _result(structured_content=None, is_error=False):
    return SimpleNamespace(
        is_error=is_error,
        structured_content=structured_content,
        content=[],
    )


def test_successful_non_empty_task_list():
    FakeSession.result = _result(
        {
            "tasks": [
                {
                    "title": "Database Project",
                    "category": "Project",
                    "status": "todo",
                    "priority": "high",
                    "due_date_only": True,
                    "due_date": "2026-12-04",
                    "due_at": None,
                }
            ],
            "total": 1,
        }
    )

    result = asyncio.run(
        mcp_client.list_student_tasks(
            STUDENT_ID,
            timezone=TIMEZONE,
        )
    )

    assert result["total"] == 1
    assert result["tasks"][0]["title"] == "Database Project"
    assert FakeAsyncClient.last_kwargs["timeout"] == 7.5
    assert FakeAsyncClient.last_kwargs["headers"] == {
        "X-Internal-API-Key": "test-key",
        "X-Student-ID": STUDENT_ID,
        "X-Timezone": TIMEZONE,
    }


def test_empty_but_valid_task_list():
    FakeSession.result = _result({"tasks": [], "total": 0})

    result = asyncio.run(
        mcp_client.list_student_tasks(
            STUDENT_ID,
            timezone=TIMEZONE,
        )
    )

    assert result == {"tasks": [], "total": 0}


def test_connection_failure_raises_controlled_error():
    FakeAsyncClient.enter_error = httpx2.ConnectError("connection refused")

    with pytest.raises(MCPUnavailableError):
        asyncio.run(
            mcp_client.list_student_tasks(
                STUDENT_ID,
                timezone=TIMEZONE,
            )
        )


def test_timeout_raises_controlled_error():
    FakeAsyncClient.enter_error = httpx2.TimeoutException("timed out")

    with pytest.raises(MCPUnavailableError):
        asyncio.run(
            mcp_client.list_student_tasks(
                STUDENT_ID,
                timezone=TIMEZONE,
            )
        )


def test_initialization_failure_raises_controlled_error():
    FakeSession.initialize_error = RuntimeError("initialize failed")
    FakeSession.result = _result({"tasks": [], "total": 0})

    with pytest.raises(MCPUnavailableError):
        asyncio.run(
            mcp_client.list_student_tasks(
                STUDENT_ID,
                timezone=TIMEZONE,
            )
        )


def test_tool_execution_error_raises_controlled_error():
    FakeSession.result = _result(
        structured_content=None,
        is_error=True,
    )

    with pytest.raises(MCPUnavailableError):
        asyncio.run(
            mcp_client.list_student_tasks(
                STUDENT_ID,
                timezone=TIMEZONE,
            )
        )


def test_missing_structured_content_raises_controlled_error():
    FakeSession.result = _result(structured_content=None)

    with pytest.raises(MCPUnavailableError):
        asyncio.run(
            mcp_client.list_student_tasks(
                STUDENT_ID,
                timezone=TIMEZONE,
            )
        )


@pytest.mark.parametrize(
    "structured_content",
    [
        {"tasks": "not a list", "total": 1},
        {"tasks": []},
        {"tasks": [], "total": "1"},
        {"tasks": [{}], "total": 1},
        {"tasks": [{"title": ""}], "total": 1},
        [],
    ],
)
def test_malformed_task_list_raises_controlled_error(structured_content):
    FakeSession.result = _result(structured_content)

    with pytest.raises(MCPUnavailableError):
        asyncio.run(
            mcp_client.list_student_tasks(
                STUDENT_ID,
                timezone=TIMEZONE,
            )
        )


def test_mcp_error_does_not_leak_tool_message(caplog):
    FakeSession.result = _result(
        structured_content=None,
        is_error=True,
    )

    with pytest.raises(MCPUnavailableError):
        asyncio.run(
            mcp_client.list_student_tasks(
                STUDENT_ID,
                timezone=TIMEZONE,
            )
        )

    assert "test-key" not in caplog.text
    assert STUDENT_ID not in caplog.text


# --- get_availability (Sprint 3) -------------------------------------------


def test_availability_is_in_the_allowed_tools():
    assert "get_availability" in mcp_client.ALLOWED_TOOLS


def _availability(**overrides):
    data = {
        "slots": [
            {
                "day": "monday",
                "start_time": "09:00",
                "end_time": "11:00",
            }
        ],
        "uses_default": False,
        "default_day": {"start_time": "09:00", "end_time": "21:00"},
    }
    data.update(overrides)
    return data


def test_successful_availability():
    payload = _availability()

    FakeSession.result = _result(payload)

    result = asyncio.run(
        mcp_client.get_student_availability(
            STUDENT_ID,
            timezone=TIMEZONE,
        )
    )

    assert result == payload
    assert FakeAsyncClient.last_kwargs["timeout"] == 7.5
    assert FakeAsyncClient.last_kwargs["headers"] == {
        "X-Internal-API-Key": "test-key",
        "X-Student-ID": STUDENT_ID,
        "X-Timezone": TIMEZONE,
    }


def test_empty_slot_list_with_a_default_day_is_valid():
    payload = _availability(
        slots=[],
        uses_default=True,
    )

    FakeSession.result = _result(payload)

    result = asyncio.run(
        mcp_client.get_student_availability(
            STUDENT_ID,
            timezone=TIMEZONE,
        )
    )

    assert result["uses_default"] is True
    assert result["slots"] == []


def test_availability_tool_error_raises_controlled_error():
    FakeSession.result = _result(structured_content=None, is_error=True)

    with pytest.raises(MCPUnavailableError):
        asyncio.run(
            mcp_client.get_student_availability(
                STUDENT_ID,
                timezone=TIMEZONE,
            )
        )


def test_missing_availability_content_raises_controlled_error():
    FakeSession.result = _result(structured_content=None)

    with pytest.raises(MCPUnavailableError):
        asyncio.run(
            mcp_client.get_student_availability(
                STUDENT_ID,
                timezone=TIMEZONE,
            )
        )


@pytest.mark.parametrize(
    "malformed",
    [
        [],
        "slots",
        # A slot that is not an object, or is missing a field.
        {"slots": ["monday"], "uses_default": False,
         "default_day": {"start_time": "09:00", "end_time": "21:00"}},
        _availability(slots=[{"day": "monday", "start_time": "09:00"}]),
        _availability(slots=[{"day": "monday", "start_time": "",
                              "end_time": "11:00"}]),
        _availability(slots=[{"day": "monday", "start_time": 900,
                              "end_time": "11:00"}]),
        # uses_default is not a boolean.
        _availability(uses_default="yes"),
        # The default day is missing or incomplete.
        _availability(default_day=None),
        _availability(default_day={"start_time": "09:00"}),
        _availability(default_day={"start_time": "", "end_time": "21:00"}),
    ],
)
def test_malformed_availability_raises_controlled_error(malformed):
    FakeSession.result = _result(malformed)

    with pytest.raises(MCPUnavailableError):
        asyncio.run(
            mcp_client.get_student_availability(
                STUDENT_ID,
                timezone=TIMEZONE,
            )
        )


def test_availability_connection_failure_raises_controlled_error():
    FakeAsyncClient.enter_error = httpx2.ConnectError("connection refused")

    with pytest.raises(MCPUnavailableError):
        asyncio.run(
            mcp_client.get_student_availability(
                STUDENT_ID,
                timezone=TIMEZONE,
            )
        )


# --- httpx2 is the client the MCP SDK needs --------------------------------
#
# `httpx2` is not a typo for `httpx`: the mcp SDK (2.3.0) is built on httpx2
# and `streamable_http_client` expects an `httpx2.AsyncClient`. Swapping the
# import to `httpx` would keep the mocked tests passing while breaking the
# real MCP path, so these tests pin the requirement down.


def test_mcp_client_uses_the_httpx2_the_mcp_sdk_uses():
    import httpx

    from mcp.client import streamable_http as sdk_transport

    # Same module object the SDK's transport imports.
    assert mcp_client.httpx2 is sdk_transport.httpx2
    # And it is httpx2, not the plain httpx library.
    assert mcp_client.httpx2 is not httpx


def test_httpx2_is_a_separate_library_from_httpx():
    import httpx

    assert httpx2 is not httpx
    # The exception hierarchies are unrelated, so `except httpx.HTTPError`
    # would not catch the transport's httpx2 errors.
    assert not issubclass(httpx2.TimeoutException, httpx.TimeoutException)
    assert not issubclass(httpx2.HTTPError, httpx.HTTPError)


def test_transport_receives_a_real_httpx2_async_client(monkeypatch):
    captured = {}

    @asynccontextmanager
    async def capturing_streamable(*args, **kwargs):
        captured.update(kwargs)
        yield (None, None)

    # Restore the genuine class so this test exercises the real construction.
    monkeypatch.setattr(
        mcp_client.httpx2,
        "AsyncClient",
        REAL_ASYNC_CLIENT,
    )
    monkeypatch.setattr(
        mcp_client,
        "streamable_http_client",
        capturing_streamable,
    )

    FakeSession.result = _result({"tasks": [], "total": 0})

    asyncio.run(
        mcp_client.list_student_tasks(
            STUDENT_ID,
            timezone=TIMEZONE,
        )
    )

    client = captured["http_client"]

    assert isinstance(client, REAL_ASYNC_CLIENT)
    # The timeout configured by MCP_TIMEOUT_SECONDS reaches the real client.
    assert client.timeout is not None
