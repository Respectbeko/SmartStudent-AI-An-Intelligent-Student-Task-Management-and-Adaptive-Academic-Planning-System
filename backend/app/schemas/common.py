"""Field types shared by the schemas."""

import re
from collections.abc import Iterable
from datetime import date
from typing import Annotated, Any

from pydantic import AwareDatetime, BeforeValidator, Field, StringConstraints

from app.errors import FIELD_LABELS

# API limits. Generous compared with the app's own (title 120, course 40,
# description 2000), so anything the app accepts is accepted here too.
TITLE_MAX = 200
COURSE_MAX = 100
DESCRIPTION_MAX = 5000


def blank_to_none(value: Any) -> Any:
    if isinstance(value, str):
        value = value.strip()
        return value or None
    return value


Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=TITLE_MAX)]
# Optional text: blank becomes None, and the length limit applies to the text only.
Course = Annotated[
    Annotated[str, Field(max_length=COURSE_MAX)] | None, BeforeValidator(blank_to_none)
]
Description = Annotated[
    Annotated[str, Field(max_length=DESCRIPTION_MAX)] | None, BeforeValidator(blank_to_none)
]


_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _iso_date(value: Any) -> Any:
    # The contract sends dates as "YYYY-MM-DD"; Pydantic alone would also take
    # Unix numbers and "2026-12-01T00:00:00".
    if isinstance(value, str) and not _ISO_DATE.fullmatch(value):
        raise ValueError("Use a date in the form YYYY-MM-DD")
    if isinstance(value, (int, float)):
        raise ValueError("Use a date in the form YYYY-MM-DD")
    return value


def _iso_datetime(value: Any) -> Any:
    if isinstance(value, (int, float)):
        raise ValueError("Use an ISO-8601 timestamp with an offset, e.g. 2026-11-20T14:00:00Z")
    return value


IsoDate = Annotated[date, BeforeValidator(_iso_date)]
# AwareDatetime: a timestamp without an offset is a 422, never guessed.
IsoDateTime = Annotated[AwareDatetime, BeforeValidator(_iso_datetime)]


def reject_nulls(values: dict[str, Any], sent: Iterable[str], non_nullable: Iterable[str]) -> None:
    """PATCH: a field that can't be cleared must not be sent as null."""
    sent = set(sent)
    for name in non_nullable:
        if name in sent and values.get(name) is None:
            raise ValueError(f"{FIELD_LABELS.get(name, name)} can't be removed.")
