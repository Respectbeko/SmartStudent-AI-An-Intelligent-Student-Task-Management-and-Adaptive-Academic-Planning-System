"""Free times: GET/PUT availability (contract v0.5)."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

AVAILABILITY = "/api/v1/availability"


def slot(day: str, start: str, end: str) -> dict[str, str]:
    return {"day": day, "start_time": start, "end_time": end}


def put(api: TestClient, headers: dict[str, str], slots: list[Any]) -> Any:
    return api.put(AVAILABILITY, json={"slots": slots}, headers=headers)


def messages(response: Any) -> list[str]:
    return [error["msg"] for error in response.json()["detail"]]


def test_no_free_times_at_first(api: TestClient, ada: dict[str, str]) -> None:
    response = api.get(AVAILABILITY, headers=ada)
    assert response.status_code == 200
    assert response.json() == {"slots": []}


def test_put_replaces_every_slot_and_sorts_them(api: TestClient, ada: dict[str, str]) -> None:
    assert put(api, ada, [slot("friday", "10:00", "11:00")]).status_code == 200

    response = put(api, ada, [
        slot("sunday", "18:00", "20:00"),
        slot("monday", "12:00", "13:00"),
        slot("monday", "09:00", "12:00"),  # touching 12:00 is fine
    ])

    expected = {"slots": [
        slot("monday", "09:00", "12:00"), slot("monday", "12:00", "13:00"), slot("sunday", "18:00", "20:00"),
    ]}
    assert response.status_code == 200
    assert response.json() == expected
    assert api.get(AVAILABILITY, headers=ada).json() == expected

    assert put(api, ada, []).json() == {"slots": []}
    assert api.get(AVAILABILITY, headers=ada).json() == {"slots": []}


@pytest.mark.parametrize(
    ("slots", "message"),
    [
        ([slot("Monday", "09:00", "10:00")], "Day must be one of"),
        ([slot("monday", "9:00", "10:00")], "Use a time in the form HH:MM, e.g. 09:00."),
        ([slot("monday", "23:00", "24:00")], "Use a time in the form HH:MM, e.g. 09:00."),
        ([slot("monday", "10:00", "09:00")], "Monday 10:00–09:00: the end must be after the start on the same day."),
        ([slot("monday", "10:00", "10:00")], "Monday 10:00–10:00: the end must be after the start on the same day."),
        ([slot("tuesday", "10:00", "10:10")], "Tuesday 10:00–10:10: a free time must last at least 15 minutes."),
        (
            [slot("monday", "09:00", "11:00"), slot("monday", "10:30", "12:00")],
            "Monday: 09:00–11:00 and 10:30–12:00 overlap.",
        ),
        ([slot("monday", f"{h:02d}:00", f"{h:02d}:30") for h in range(8, 15)], "Monday can have at most 6 free times."),
    ],
)
def test_invalid_slots_are_422_with_a_readable_message(
    api: TestClient, ada: dict[str, str], slots: list[Any], message: str
) -> None:
    put(api, ada, [slot("friday", "10:00", "11:00")])

    response = put(api, ada, slots)

    assert response.status_code == 422
    assert any(m.startswith(message) for m in messages(response)), messages(response)
    # Nothing was replaced.
    assert api.get(AVAILABILITY, headers=ada).json() == {"slots": [slot("friday", "10:00", "11:00")]}


def test_six_slots_a_day_are_allowed(api: TestClient, ada: dict[str, str]) -> None:
    six = [slot("monday", f"{h:02d}:00", f"{h:02d}:30") for h in range(8, 14)]
    assert put(api, ada, six).status_code == 200


def test_each_student_has_their_own_free_times(api: TestClient, ada: dict[str, str], bob: dict[str, str]) -> None:
    put(api, ada, [slot("monday", "09:00", "10:00")])
    assert api.get(AVAILABILITY, headers=bob).json() == {"slots": []}
    put(api, bob, [])
    assert api.get(AVAILABILITY, headers=ada).json() == {"slots": [slot("monday", "09:00", "10:00")]}


def test_free_times_need_a_sign_in(api: TestClient) -> None:
    assert api.get(AVAILABILITY).status_code == 401
    assert api.put(AVAILABILITY, json={"slots": []}).status_code == 401


def test_weekdays_are_plain_strings_with_a_number() -> None:
    from app.schemas import Weekday

    assert [day.number for day in Weekday] == list(range(7))
    assert Weekday.from_index(6) is Weekday.SUNDAY
    assert Weekday.MONDAY.index("d") == 3  # str methods still work
