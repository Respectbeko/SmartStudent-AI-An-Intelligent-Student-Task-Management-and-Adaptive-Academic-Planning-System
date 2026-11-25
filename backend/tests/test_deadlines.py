from datetime import date, datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.deadlines import Deadline, DeadlineError, apply_deadline_patch, end_of_day, resolve_deadline
from app.timezones import RequestZone, parse_zone

ISTANBUL = ZoneInfo("Europe/Istanbul")
NEW_YORK = ZoneInfo("America/New_York")
UTC = ZoneInfo("UTC")


def utc(*args: int) -> datetime:
    return datetime(*args, tzinfo=timezone.utc)


# --- X-Timezone -------------------------------------------------------------

@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("Europe/Istanbul", "Europe/Istanbul"),
        ("  Asia/Tokyo ", "Asia/Tokyo"),
        (None, "UTC"),
        ("", "UTC"),
        ("Mars/Olympus_Mons", "UTC"),
        ("../../etc/passwd", "UTC"),
        ("/etc/localtime", "UTC"),
        ("x" * 100, "UTC"),
    ],
)
def test_parse_zone_falls_back_to_utc(header: str | None, expected: str) -> None:
    assert parse_zone(header).key == expected


def test_the_request_zone_comes_from_the_header() -> None:
    app = FastAPI()

    @app.get("/zone")
    def zone(request_zone: RequestZone) -> dict[str, str]:
        return {"zone": request_zone.key}

    client = TestClient(app)
    assert client.get("/zone", headers={"X-Timezone": "Europe/Istanbul"}).json() == {
        "zone": "Europe/Istanbul"
    }
    assert client.get("/zone").json() == {"zone": "UTC"}


# --- 23:59 in the student's zone --------------------------------------------

def test_end_of_day_is_2359_in_the_given_zone() -> None:
    # The contract's example: "due 20 Nov" in Istanbul (UTC+3).
    assert end_of_day(date(2026, 11, 20), ISTANBUL) == utc(2026, 11, 20, 20, 59)


def test_end_of_day_follows_daylight_saving_time() -> None:
    assert end_of_day(date(2026, 7, 1), NEW_YORK) == utc(2026, 7, 2, 3, 59)  # EDT, UTC-4
    assert end_of_day(date(2026, 12, 1), NEW_YORK) == utc(2026, 12, 2, 4, 59)  # EST, UTC-5


# --- create -------------------------------------------------------------------

def test_resolve_date_only_uses_due_date_over_due_at() -> None:
    deadline = resolve_deadline(
        due_at=utc(2026, 11, 1, 9, 0), due_date_only=True, due_date=date(2026, 12, 1), zone=ISTANBUL
    )

    assert deadline == Deadline(utc(2026, 12, 1, 20, 59), True, date(2026, 12, 1))


def test_resolve_date_only_without_due_date_takes_the_local_day_of_due_at() -> None:
    # 22:30 UTC on 20 Nov is already 21 Nov in Istanbul.
    deadline = resolve_deadline(utc(2026, 11, 20, 22, 30), True, None, ISTANBUL)

    assert deadline == Deadline(utc(2026, 11, 21, 20, 59), True, date(2026, 11, 21))


def test_resolve_timed_deadline_is_kept_and_stored_in_utc() -> None:
    local = datetime(2026, 11, 20, 17, 0, tzinfo=ISTANBUL)

    deadline = resolve_deadline(local, False, None, ISTANBUL)

    assert deadline == Deadline(utc(2026, 11, 20, 14, 0), False, None)
    assert deadline.due_at is not None and deadline.due_at.tzinfo == timezone.utc


def test_resolve_no_deadline() -> None:
    assert resolve_deadline(None, False, None, ISTANBUL) == Deadline.none()


def test_resolve_rejects_impossible_combinations() -> None:
    with pytest.raises(DeadlineError):
        resolve_deadline(None, True, None, UTC)
    with pytest.raises(DeadlineError):
        resolve_deadline(None, False, date(2026, 12, 1), UTC)


# --- PATCH --------------------------------------------------------------------

TIMED = Deadline(utc(2026, 11, 20, 14, 0), False, None)
DATE_ONLY = Deadline(utc(2026, 11, 20, 20, 59), True, date(2026, 11, 20))


def patch(current: Deadline, zone: ZoneInfo = ISTANBUL, **fields: Any) -> Deadline:
    return apply_deadline_patch(current, fields, zone)


def test_patch_without_deadline_fields_changes_nothing() -> None:
    assert patch(DATE_ONLY, title="x") is DATE_ONLY


def test_patch_what_the_app_sends_for_each_shape() -> None:
    # The app always sends all three fields.
    assert patch(TIMED, due_at=utc(2026, 12, 1, 20, 59), due_date_only=True,
                 due_date=date(2026, 12, 1)) == Deadline(utc(2026, 12, 1, 20, 59), True, date(2026, 12, 1))
    assert patch(DATE_ONLY, due_at=utc(2026, 11, 22, 9, 0), due_date_only=False,
                 due_date=None) == Deadline(utc(2026, 11, 22, 9, 0), False, None)
    assert patch(DATE_ONLY, due_at=None, due_date_only=False, due_date=None) == Deadline.none()


def test_patch_new_due_at_on_a_date_only_task_is_not_ignored() -> None:
    # Contract v0.4 proposal: never silently keep the stored day.
    assert patch(DATE_ONLY, due_at=utc(2026, 11, 25, 12, 0)) == Deadline(
        utc(2026, 11, 25, 20, 59), True, date(2026, 11, 25)
    )


def test_patch_due_date_alone_makes_the_deadline_date_only() -> None:
    assert patch(TIMED, due_date=date(2026, 12, 3)) == Deadline(
        utc(2026, 12, 3, 20, 59), True, date(2026, 12, 3)
    )


def test_patch_due_date_is_computed_in_the_request_zone() -> None:
    assert patch(TIMED, zone=NEW_YORK, due_date=date(2026, 12, 3)) == Deadline(
        utc(2026, 12, 4, 4, 59), True, date(2026, 12, 3)
    )


def test_patch_null_due_at_removes_the_deadline() -> None:
    assert patch(TIMED, due_at=None) == Deadline.none()
    assert patch(DATE_ONLY, due_at=None) == Deadline.none()


def test_patch_switching_shape_keeps_the_day_or_instant() -> None:
    assert patch(TIMED, due_date_only=True) == Deadline(utc(2026, 11, 20, 20, 59), True, date(2026, 11, 20))
    assert patch(DATE_ONLY, due_date_only=False) == Deadline(utc(2026, 11, 20, 20, 59), False, None)


def test_patch_null_due_date_on_a_timed_task_is_a_no_op() -> None:
    assert patch(TIMED, due_date=None) == TIMED
    assert patch(Deadline.none(), due_date=None) == Deadline.none()


def test_patch_null_due_date_means_not_date_only() -> None:
    # The contract: the app sends due_date: null for a timed deadline.
    assert patch(DATE_ONLY, due_at=utc(2026, 11, 22, 9, 0), due_date=None) == Deadline(
        utc(2026, 11, 22, 9, 0), False, None
    )
    assert patch(DATE_ONLY, due_date=None) == Deadline(utc(2026, 11, 20, 20, 59), False, None)


@pytest.mark.parametrize(
    ("current", "fields"),
    [
        (TIMED, {"due_date_only": False, "due_date": date(2026, 12, 1)}),
        (DATE_ONLY, {"due_date_only": True, "due_date": None}),
        (DATE_ONLY, {"due_date_only": True, "due_at": None}),
        (Deadline.none(), {"due_date_only": True}),
        (TIMED, {"due_date_only": None}),
    ],
)
def test_patch_rejects_impossible_combinations(current: Deadline, fields: dict[str, Any]) -> None:
    with pytest.raises(DeadlineError):
        apply_deadline_patch(current, fields, ISTANBUL)
