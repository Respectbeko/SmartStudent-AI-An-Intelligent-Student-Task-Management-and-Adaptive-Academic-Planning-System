"""The request's time zone, from the `X-Timezone` header (contract v0.4)."""

from typing import Annotated
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import Depends, Header

UTC_ZONE = ZoneInfo("UTC")


def parse_zone(header_value: str | None) -> ZoneInfo:
    """An IANA zone such as `Europe/Istanbul`. Missing or unknown falls back to UTC."""
    if not header_value:
        return UTC_ZONE
    name = header_value.strip()
    # zoneinfo also accepts file-system-like keys; reject anything that isn't
    # a plain IANA name before it reaches the lookup.
    if not name or len(name) > 64 or name.startswith(("/", ".")) or ".." in name or "\\" in name:
        return UTC_ZONE
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return UTC_ZONE


def get_request_zone(x_timezone: Annotated[str | None, Header()] = None) -> ZoneInfo:
    return parse_zone(x_timezone)


RequestZone = Annotated[ZoneInfo, Depends(get_request_zone)]
