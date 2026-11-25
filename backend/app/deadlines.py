"""Deadline rules from the API contract (v0.4, section "Deadlines").

A deadline is one of three shapes:

| Case          | due_at                               | due_date_only | due_date     |
|---------------|--------------------------------------|---------------|--------------|
| Date and time | the instant (UTC)                    | False         | None         |
| Date only     | 23:59 that day in the request's zone | True          | "YYYY-MM-DD" |
| No deadline   | None                                 | False         | None         |

For a date-only deadline `due_date` is the source of truth; `due_at` is derived
from it with the request's `X-Timezone` (never the server's zone). The functions
here are pure, so the routers stay thin and the rules are tested in one place.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, time, timezone
from typing import Any
from zoneinfo import ZoneInfo

DATE_ONLY_TIME = time(23, 59)

_DEADLINE_FIELDS = ("due_at", "due_date_only", "due_date")


ONLY_DATE_ONLY_HAS_A_DUE_DATE = "A due date can only be set for a deadline without a time."
OUT_OF_RANGE = "This date is out of range."


class DeadlineError(ValueError):
    """An impossible deadline combination. The message is shown to the student."""


@dataclass(frozen=True)
class Deadline:
    due_at: datetime | None
    due_date_only: bool
    due_date: date | None

    @classmethod
    def none(cls) -> "Deadline":
        return cls(due_at=None, due_date_only=False, due_date=None)


def end_of_day(day: date, zone: ZoneInfo) -> datetime:
    """23:59 on `day` in `zone`, as a UTC instant.

    Raises DeadlineError when that instant is outside what Python can hold
    (e.g. 9999-12-31 west of UTC), so the API answers 422, not 500.
    """
    try:
        return datetime.combine(day, DATE_ONLY_TIME, tzinfo=zone).astimezone(timezone.utc)
    except OverflowError:
        raise DeadlineError(OUT_OF_RANGE) from None


def to_utc(instant: datetime) -> datetime:
    try:
        return instant.astimezone(timezone.utc)
    except OverflowError:  # e.g. 0001-01-01T00:00:00+05:00
        raise DeadlineError(OUT_OF_RANGE) from None


def _local_day(instant: datetime, zone: ZoneInfo) -> date:
    try:
        return instant.astimezone(zone).date()
    except OverflowError:
        raise DeadlineError(OUT_OF_RANGE) from None


def _date_only(day: date, zone: ZoneInfo) -> Deadline:
    return Deadline(due_at=end_of_day(day, zone), due_date_only=True, due_date=day)


def _timed(due_at: datetime | None) -> Deadline:
    if due_at is None:
        return Deadline.none()
    return Deadline(due_at=to_utc(due_at), due_date_only=False, due_date=None)


def resolve_deadline(
    due_at: datetime | None,
    due_date_only: bool,
    due_date: date | None,
    zone: ZoneInfo,
) -> Deadline:
    """The stored deadline for a create (task or confirmed proposal).

    - Date only: `due_date` wins; without it, the day of `due_at` in `zone`.
    - Otherwise `due_date` must be absent and `due_at` is kept as is (or None).
    """
    if due_date_only:
        if due_date is not None:
            return _date_only(due_date, zone)
        if due_at is not None:
            return _date_only(_local_day(due_at, zone), zone)
        raise DeadlineError("A date-only deadline needs a date.")
    if due_date is not None:
        raise DeadlineError(ONLY_DATE_ONLY_HAS_A_DUE_DATE)
    return _timed(due_at)


def apply_deadline_patch(current: Deadline, patch: Mapping[str, Any], zone: ZoneInfo) -> Deadline:
    """The deadline after a PATCH. `patch` holds only the fields the client sent.

    Rules (contract v0.4, JSON merge-patch):
    - No deadline field sent: unchanged.
    - `due_date` sent with a value: that day, date only (`due_date_only: false`
      in the same request is a contradiction and fails).
    - `due_at` sent with a value: that instant, or that instant's day if the
      result is date only. A new `due_at` is never ignored in favour of the
      stored day.
    - `due_at: null` (without a new `due_date`): the deadline is removed.
    - `due_date: null` without `due_date_only`: the deadline is not date only
      (a date-only task keeps its instant as a timed deadline).
    - Only `due_date_only` sent: switch shape and keep the day/instant.
    - A date-only result without any day (e.g. `due_date_only: true` with
      `due_date: null`) fails; to remove a deadline, send `due_at: null`.
    """
    if not any(field in patch for field in _DEADLINE_FIELDS):
        return current

    new_due_date: date | None = patch.get("due_date")
    new_due_at: datetime | None = patch.get("due_at")
    sent_due_date = "due_date" in patch
    sent_due_at = "due_at" in patch

    if "due_date_only" in patch:
        date_only = patch["due_date_only"]
        if date_only is None:
            raise DeadlineError("due_date_only can't be null.")
    elif new_due_date is not None:
        date_only = True
    elif sent_due_date:
        # An explicit `due_date: null` is how a client says "not date only"
        # (the app sends it for timed deadlines and for no deadline).
        date_only = False
    elif sent_due_at:
        # A new instant (or null) for a date-only task keeps it date only only
        # if the client also said so; otherwise it becomes a timed deadline.
        date_only = current.due_date_only and new_due_at is not None
    else:
        date_only = current.due_date_only

    if not date_only:
        if new_due_date is not None:
            raise DeadlineError(ONLY_DATE_ONLY_HAS_A_DUE_DATE)
        # A sent `due_at` (or null) replaces the instant; otherwise the stored
        # instant stays, now as a timed deadline (`due_date: null` is a no-op).
        return _timed(new_due_at if sent_due_at else current.due_at)

    if new_due_date is not None:
        return _date_only(new_due_date, zone)
    if sent_due_at and new_due_at is not None:
        return _date_only(_local_day(new_due_at, zone), zone)
    if (sent_due_at and new_due_at is None) or sent_due_date:
        raise DeadlineError("A date-only deadline needs a date.")
    # Switching an existing deadline to date only: keep its day.
    if current.due_date is not None:
        return _date_only(current.due_date, zone)
    if current.due_at is not None:
        return _date_only(_local_day(current.due_at, zone), zone)
    raise DeadlineError("A date-only deadline needs a date.")
