import hmac
import logging
import uuid
from dataclasses import dataclass
from typing import Annotated
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import Header, HTTPException

from app import config


logger = logging.getLogger(__name__)

INTERNAL_KEY_HEADER = "X-Internal-API-Key"
STUDENT_HEADER = "X-Student-ID"
TIMEZONE_HEADER = "X-Timezone"

INVALID_KEY_DETAIL = "Missing or incorrect X-Internal-API-Key."
NOT_CONFIGURED_DETAIL = "The AI service is not configured."


@dataclass(frozen=True)
class InternalCaller:
    """The authenticated internal caller.

    Identity comes from the X-Student-ID header, never from the request body
    or the model (issue #9).
    """

    student_id: str
    student_uuid: uuid.UUID
    timezone: str | None = None

    def verify_student(self, body_student_id: str) -> None:
        """The body must name the same student as the X-Student-ID header."""

        try:
            body_uuid = uuid.UUID(body_student_id.strip())
        except (ValueError, AttributeError):
            raise HTTPException(
                status_code=400,
                detail="student_id in the request body must be a UUID.",
            ) from None

        if body_uuid != self.student_uuid:
            raise HTTPException(
                status_code=400,
                detail=(
                    "X-Student-ID does not match student_id "
                    "in the request body."
                ),
            )


def require_internal_caller(
    x_internal_api_key: Annotated[
        str | None, Header(alias=INTERNAL_KEY_HEADER)
    ] = None,
    x_student_id: Annotated[
        str | None, Header(alias=STUDENT_HEADER)
    ] = None,
    x_timezone: Annotated[
        str | None, Header(alias=TIMEZONE_HEADER)
    ] = None,
) -> InternalCaller:
    """Authenticate a request from the backend.

    The key is compared in constant time. A missing server-side key fails
    closed with 503, so a misconfigured deployment never accepts requests.
    The provided key is never logged or echoed back.
    """

    expected_key = config.INTERNAL_API_KEY

    if not expected_key:
        logger.error(
            "INTERNAL_API_KEY is not configured; "
            "internal requests are refused."
        )
        raise HTTPException(status_code=503, detail=NOT_CONFIGURED_DETAIL)

    if not x_internal_api_key or not hmac.compare_digest(
        x_internal_api_key.encode("utf-8"),
        expected_key.encode("utf-8"),
    ):
        logger.warning("Internal request rejected: missing or wrong API key.")
        raise HTTPException(status_code=401, detail=INVALID_KEY_DETAIL)

    if not x_student_id or not x_student_id.strip():
        raise HTTPException(
            status_code=400,
            detail="X-Student-ID header is required.",
        )

    student_id = x_student_id.strip()

    try:
        student_uuid = uuid.UUID(student_id)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail="X-Student-ID must be the student's id (a UUID).",
        ) from None

    timezone = None

    if x_timezone is not None and x_timezone.strip():
        timezone = x_timezone.strip()

        try:
            ZoneInfo(timezone)
        except (ZoneInfoNotFoundError, ValueError):
            raise HTTPException(
                status_code=422,
                detail="X-Timezone must be a valid IANA time zone name.",
            ) from None

    return InternalCaller(
        student_id=student_id,
        student_uuid=student_uuid,
        timezone=timezone,
    )
