"""The current time, replaceable in tests (`app.state.clock`)."""

from collections.abc import Callable
from datetime import datetime, timezone
from typing import Annotated

from fastapi import Depends, Request

Clock = Callable[[], datetime]


def system_clock() -> datetime:
    return datetime.now(timezone.utc)


def get_clock(request: Request) -> Clock:
    return request.app.state.clock


AppClock = Annotated[Clock, Depends(get_clock)]
