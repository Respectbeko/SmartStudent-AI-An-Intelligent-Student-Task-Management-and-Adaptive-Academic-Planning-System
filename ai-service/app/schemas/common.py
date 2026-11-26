from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, field_validator


class TimeContextModel(BaseModel):
    """The time context every internal AI request carries (issue #9).

    The backend sends the student's IANA time zone and the current UTC time,
    so relative dates such as "next Friday" can be resolved correctly. Invalid
    values are rejected here, before any model or MCP call is made.
    """

    timezone: str
    current_time_utc: str

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        value = value.strip()

        if not value:
            raise ValueError("timezone must not be empty.")

        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError(
                "timezone must be a valid IANA time zone name, "
                "for example Europe/Istanbul."
            ) from None

        return value

    @field_validator("current_time_utc")
    @classmethod
    def validate_current_time_utc(cls, value: str) -> str:
        value = value.strip()

        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            raise ValueError(
                "current_time_utc must be an ISO-8601 timestamp."
            ) from None

        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError(
                "current_time_utc must include a timezone offset."
            )

        return value
