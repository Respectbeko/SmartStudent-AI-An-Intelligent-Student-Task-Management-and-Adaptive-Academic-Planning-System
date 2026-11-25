"""tasks CRUD (contract "Tasks" and "Deadlines", v0.4)."""

import re
import time
import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient

TASKS = "/api/v1/tasks"
UTC_Z = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z")

TASK_FIELDS = {
    "id", "title", "description", "course", "due_at", "due_date_only", "due_date",
    "priority", "status", "category", "estimated_minutes", "created_at", "updated_at",
}


def create(api: TestClient, headers: dict[str, str], **fields: Any) -> dict[str, Any]:
    response = api.post(TASKS, json={"title": "Essay", **fields}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def test_create_with_only_a_title_uses_the_defaults(api: TestClient, ada: dict[str, str]) -> None:
    task = create(api, ada)
    assert set(task) == TASK_FIELDS
    assert task["status"] == "todo"
    assert task["priority"] == "medium"
    assert task["category"] == "other"
    assert task["due_at"] is None and task["due_date"] is None and task["due_date_only"] is False
    assert task["description"] is None and task["course"] is None
    assert UTC_Z.fullmatch(task["created_at"]) and UTC_Z.fullmatch(task["updated_at"])


def test_create_with_every_field_as_the_app_sends_it(api: TestClient, ada: dict[str, str]) -> None:
    task = create(
        api, ada,
        title="  Lab report  ", description="Error analysis", course="PHYS 102",
        due_at="2026-11-20T17:00:00+03:00", due_date_only=False, due_date=None,
        priority="high", category="assignment",
    )
    assert task["title"] == "Lab report"
    assert task["due_at"] == "2026-11-20T14:00:00Z"
    assert task["priority"] == "high" and task["category"] == "assignment"


def test_a_date_only_deadline_is_2359_in_the_request_zone(api: TestClient, ada: dict[str, str]) -> None:
    task = create(api, ada, due_date_only=True, due_date="2026-12-02", due_at="2026-12-02T20:59:00Z")
    assert task["due_date"] == "2026-12-02"
    assert task["due_at"] == "2026-12-02T20:59:00Z"  # Istanbul, UTC+3

    tokyo = {**ada, "X-Timezone": "Asia/Tokyo"}
    task = create(api, tokyo, due_date_only=True, due_date="2026-12-02")
    assert task["due_at"] == "2026-12-02T14:59:00Z"


def test_a_missing_or_unknown_zone_falls_back_to_utc(api: TestClient, ada: dict[str, str]) -> None:
    for zone in (None, "Mars/Olympus", "../etc/passwd"):
        headers = {"Authorization": ada["Authorization"]}
        if zone:
            headers["X-Timezone"] = zone
        task = create(api, headers, due_date_only=True, due_date="2026-12-02")
        assert task["due_at"] == "2026-12-02T23:59:00Z"


def test_a_date_only_deadline_without_due_date_uses_the_day_of_due_at(
    api: TestClient, ada: dict[str, str]
) -> None:
    # Older clients (contract v0.3) send only due_at.
    task = create(api, ada, due_date_only=True, due_at="2026-12-02T20:59:00Z")
    assert task["due_date"] == "2026-12-02"


@pytest.mark.parametrize(
    "fields",
    [
        {"title": ""},
        {"title": "   "},
        {"title": "x" * 201},
        {"due_at": "2026-11-20T14:00:00"},  # no offset
        {"due_date": "2026-12-02"},  # due_date without due_date_only
        {"due_date_only": True},  # date only without a date
        {"due_date_only": True, "due_date": "02.12.2026"},
        {"priority": "urgent"},
        {"category": "Assignment"},  # the contract's values are lower case
        {"status": "done"} | {"title": None},
    ],
)
def test_invalid_creates_are_422(api: TestClient, ada: dict[str, str], fields: dict[str, Any]) -> None:
    response = api.post(TASKS, json={"title": "Essay", **fields}, headers=ada)
    assert response.status_code == 422
    assert all(error["msg"] for error in response.json()["detail"])


def test_the_list_is_sorted_by_deadline_with_no_deadline_last(api: TestClient, ada: dict[str, str]) -> None:
    create(api, ada, title="none")
    create(api, ada, title="later", due_at="2026-12-10T10:00:00Z")
    create(api, ada, title="sooner", due_date_only=True, due_date="2026-12-01")
    create(api, ada, title="none 2")
    titles = [task["title"] for task in api.get(TASKS, headers=ada).json()]
    assert titles == ["sooner", "later", "none", "none 2"]


def test_the_list_filters_by_status_and_course(api: TestClient, ada: dict[str, str]) -> None:
    done = create(api, ada, title="a", course="CS 101")
    create(api, ada, title="b", course="CS 101")
    create(api, ada, title="c", course="MATH 201")
    api.patch(f"{TASKS}/{done['id']}", json={"status": "done"}, headers=ada)

    def titles(query: str) -> list[str]:
        return [task["title"] for task in api.get(f"{TASKS}?{query}", headers=ada).json()]

    assert titles("status=done") == ["a"]
    assert titles("status=todo") == ["b", "c"]
    assert titles("course=CS%20101") == ["a", "b"]
    assert titles("status=todo&course=CS%20101") == ["b"]
    assert titles("course=") == ["a", "b", "c"]
    response = api.get(f"{TASKS}?status=completed", headers=ada)
    assert response.status_code == 422
    assert response.json()["detail"][0]["msg"].startswith("Status must be one of")


def test_students_only_see_their_own_tasks(
    api: TestClient, ada: dict[str, str], bob: dict[str, str]
) -> None:
    task = create(api, ada)
    path = f"{TASKS}/{task['id']}"
    assert api.get(TASKS, headers=bob).json() == []
    assert api.get(path, headers=bob).status_code == 404
    assert api.patch(path, json={"title": "Mine now"}, headers=bob).status_code == 404
    assert api.delete(path, headers=bob).status_code == 404
    assert api.get(path, headers=ada).json()["title"] == "Essay"


def test_get_one_task(api: TestClient, ada: dict[str, str]) -> None:
    task = create(api, ada)
    assert api.get(f"{TASKS}/{task['id']}", headers=ada).json() == task


@pytest.mark.parametrize("task_id", [str(uuid.uuid4()), "not-a-uuid", "1"])
def test_unknown_and_malformed_ids_are_404(api: TestClient, ada: dict[str, str], task_id: str) -> None:
    for response in (
        api.get(f"{TASKS}/{task_id}", headers=ada),
        api.patch(f"{TASKS}/{task_id}", json={"title": "x"}, headers=ada),
        api.delete(f"{TASKS}/{task_id}", headers=ada),
    ):
        assert response.status_code == 404
        assert response.json() == {"detail": "This task doesn't exist or was deleted."}


def test_every_tasks_endpoint_needs_a_token(api: TestClient) -> None:
    some_id = str(uuid.uuid4())
    for method, path in [
        ("GET", TASKS), ("POST", TASKS), ("GET", f"{TASKS}/{some_id}"),
        ("PATCH", f"{TASKS}/{some_id}"), ("DELETE", f"{TASKS}/{some_id}"),
        ("POST", f"{TASKS}/extract"), ("POST", f"{TASKS}/proposals/confirm"),
    ]:
        assert api.request(method, path, json={}).status_code == 401, (method, path)


def test_patch_changes_only_the_sent_fields(api: TestClient, ada: dict[str, str]) -> None:
    task = create(api, ada, description="Notes", course="CS 101", priority="low")
    response = api.patch(f"{TASKS}/{task['id']}", json={"status": "done"}, headers=ada)
    assert response.status_code == 200
    patched = response.json()
    assert patched["status"] == "done"
    assert {k: v for k, v in patched.items() if k not in ("status", "updated_at")} == {
        k: v for k, v in task.items() if k not in ("status", "updated_at")
    }


def test_patch_updates_updated_at(api: TestClient, ada: dict[str, str]) -> None:
    task = create(api, ada)
    time.sleep(0.01)
    patched = api.patch(f"{TASKS}/{task['id']}", json={"title": "New"}, headers=ada).json()
    assert patched["updated_at"] > task["updated_at"]
    assert patched["created_at"] == task["created_at"]


def test_patch_null_clears_the_nullable_fields(api: TestClient, ada: dict[str, str]) -> None:
    task = create(api, ada, description="Notes", course="CS 101", due_at="2026-12-01T10:00:00Z")
    patched = api.patch(
        f"{TASKS}/{task['id']}",
        json={"description": None, "course": None, "due_at": None, "due_date": None},
        headers=ada,
    ).json()
    assert patched["description"] is None and patched["course"] is None
    assert patched["due_at"] is None and patched["due_date_only"] is False
    assert patched["title"] == "Essay"


def test_patch_with_the_apps_full_body(api: TestClient, ada: dict[str, str]) -> None:
    # TaskDraft.toPatchBody: every editable field, explicit nulls for blanks.
    task = create(api, ada, description="Notes", due_at="2026-12-01T10:00:00Z")
    body = {
        "title": "Essay v2", "description": None, "course": None,
        "due_at": "2026-12-05T20:59:00Z", "due_date_only": True, "due_date": "2026-12-05",
        "priority": "high", "category": "project",
    }
    patched = api.patch(f"{TASKS}/{task['id']}", json=body, headers=ada).json()
    assert patched["title"] == "Essay v2" and patched["description"] is None
    assert patched["due_date"] == "2026-12-05" and patched["due_at"] == "2026-12-05T20:59:00Z"
    assert patched["priority"] == "high" and patched["category"] == "project"


def test_patch_a_new_due_at_on_a_date_only_task_isnt_dropped(api: TestClient, ada: dict[str, str]) -> None:
    # Contract v0.4 proposal: never silently keep the stored day.
    task = create(api, ada, due_date_only=True, due_date="2026-12-02")
    patched = api.patch(
        f"{TASKS}/{task['id']}", json={"due_at": "2026-12-09T20:59:00Z", "due_date_only": True}, headers=ada
    ).json()
    assert patched["due_date"] == "2026-12-09"


def test_patch_from_date_only_to_a_timed_deadline(api: TestClient, ada: dict[str, str]) -> None:
    task = create(api, ada, due_date_only=True, due_date="2026-12-02")
    patched = api.patch(
        f"{TASKS}/{task['id']}",
        json={"due_at": "2026-12-02T09:00:00Z", "due_date_only": False, "due_date": None},
        headers=ada,
    ).json()
    assert patched["due_at"] == "2026-12-02T09:00:00Z"
    assert patched["due_date_only"] is False and patched["due_date"] is None


@pytest.mark.parametrize(
    "body",
    [
        {"title": None},
        {"status": None},
        {"priority": None},
        {"category": None},
        {"due_date_only": None},
        {"status": "completed"},
        {"due_date_only": True, "due_date": None},
        {"due_date_only": False, "due_date": "2026-12-02"},
    ],
)
def test_invalid_patches_are_422_and_change_nothing(
    api: TestClient, ada: dict[str, str], body: dict[str, Any]
) -> None:
    task = create(api, ada, due_date_only=True, due_date="2026-12-02")
    response = api.patch(f"{TASKS}/{task['id']}", json=body, headers=ada)
    assert response.status_code == 422
    assert api.get(f"{TASKS}/{task['id']}", headers=ada).json() == task


def test_an_empty_patch_changes_nothing(api: TestClient, ada: dict[str, str]) -> None:
    task = create(api, ada)
    response = api.patch(f"{TASKS}/{task['id']}", json={}, headers=ada)
    assert response.status_code == 200
    assert response.json() == task


def test_delete_then_404(api: TestClient, ada: dict[str, str]) -> None:
    task = create(api, ada)
    path = f"{TASKS}/{task['id']}"
    response = api.delete(path, headers=ada)
    assert response.status_code == 204 and response.content == b""
    assert api.get(path, headers=ada).status_code == 404
    # A retried delete: the app treats this 404 as success.
    assert api.delete(path, headers=ada).status_code == 404


@pytest.mark.parametrize(
    ("zone", "fields"),
    [
        # 23:59 on the last representable day, west of UTC, is past year 9999.
        ("Pacific/Honolulu", {"due_date_only": True, "due_date": "9999-12-31"}),
        ("Europe/Istanbul", {"due_at": "0001-01-01T00:00:00+05:00"}),
        ("Pacific/Honolulu", {"due_date_only": True, "due_at": "0001-01-01T00:00:00+00:00"}),
    ],
)
def test_dates_out_of_range_are_422_not_500(
    api: TestClient, ada: dict[str, str], zone: str, fields: dict[str, Any]
) -> None:
    headers = {**ada, "X-Timezone": zone}
    response = api.post(TASKS, json={"title": "Essay", **fields}, headers=headers)
    assert response.status_code == 422
    assert response.json() == {"detail": "This date is out of range."}

    task = create(api, ada)
    response = api.patch(f"{TASKS}/{task['id']}", json=fields, headers=headers)
    assert response.status_code == 422
    assert api.get(f"{TASKS}/{task['id']}", headers=ada).json() == task


# --- estimated_minutes (contract v0.5) ---------------------------------------------


def test_estimated_minutes_is_optional_and_can_be_cleared(api: TestClient, ada: dict[str, str]) -> None:
    assert create(api, ada)["estimated_minutes"] is None  # no default of 60

    task = create(api, ada, estimated_minutes=90)
    assert task["estimated_minutes"] == 90

    url = f"{TASKS}/{task['id']}"
    assert api.patch(url, json={"title": "Renamed"}, headers=ada).json()["estimated_minutes"] == 90
    assert api.patch(url, json={"estimated_minutes": 45}, headers=ada).json()["estimated_minutes"] == 45
    assert api.patch(url, json={"estimated_minutes": None}, headers=ada).json()["estimated_minutes"] is None


@pytest.mark.parametrize(
    ("minutes", "message"),
    [(14, "Estimated time must be at least 15 minutes."), (1441, "Estimated time can be at most 1440 minutes.")],
)
def test_estimated_minutes_outside_15_to_1440_is_422(
    api: TestClient, ada: dict[str, str], minutes: int, message: str
) -> None:
    response = api.post(TASKS, json={"title": "Essay", "estimated_minutes": minutes}, headers=ada)
    assert response.status_code == 422
    assert response.json()["detail"][0]["msg"] == message
