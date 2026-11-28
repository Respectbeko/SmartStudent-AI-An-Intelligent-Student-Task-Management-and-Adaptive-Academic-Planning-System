"""Sprint 3: planning advice for a study plan (contract v0.5, decision 7).

The backend asks which of the student's open tasks to work on first and for
how long. This module gathers the inputs (the request's, or the backend's own
tasks and free times over MCP), asks the model once, and then normalises the
answer into the contract's shape.

The model's answer is untrusted input: unknown or repeated task ids are
dropped, minutes are clamped, texts are de-marked-down and cut, and any task
the model forgot is appended in a deterministic order without a rationale
(the backend then shows its own deadline text). An answer with no usable
task at all is no advice: a 503, so the backend plans by itself and tells
the student so.
"""

import json
import logging
import math
from datetime import date, datetime, time, timezone

from app.agents.chat_reply import to_plain_text
from app.agents.task_extraction import _build_time_context, _ollama_chat
from app.config import PLAN_ADVICE_TIMEOUT_SECONDS
from app.errors import OllamaUnavailableError
from app.mcp.client import (
    get_student_availability,
    list_student_tasks,
    validate_availability,
)
from app.schemas.plan_advice import (
    FreeTimeSlotInput,
    PlanAdviceRequest,
    PlanAdviceResponse,
    PlanTaskInput,
    TaskAdviceItem,
)
from pydantic import ValidationError


logger = logging.getLogger(__name__)

# Minutes planned for one session when neither the student's own estimate nor
# the model's answer gives a number.
CATEGORY_MINUTES = {
    "exam": 120,
    "project": 120,
    "assignment": 90,
    "presentation": 90,
    "quiz": 60,
    "other": 60,
}

MINUTES_MIN = 15
MINUTES_MAX = 1440

RATIONALE_MAX = 300
SUMMARY_MAX = 1000

# Monday first, like the backend's free times.
WEEKDAYS = (
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
)

# Earliest deadline first, then priority: the same order the backend's own
# scheduler uses when it plans without the AI.
_PRIORITY_RANK = {"high": 0, "medium": 1, "low": 2}

DONE_STATUSES = frozenset({"done"})

# The backend's planner uses this day when the student has set no free times
# (MCP get_availability "default_day"); the backend then sends free_times [].
DEFAULT_DAY = ("09:00", "21:00")

NO_OPEN_TASKS_SUMMARY = "No open tasks need scheduling in this period."

# Long enough for a few short rationales, and keeps qwen2.5:3b fast.
ADVICE_MAX_TOKENS = 600

SYSTEM_PROMPT = (
    "You are SmartStudent AI, a study planning assistant for university "
    "students, inside the SmartStudent app. You suggest which of the "
    "student's open academic tasks to work on first, and for how long.\n\n"
    "{time_context}\n\n"

    "WHAT YOU RECEIVE:\n"
    "- a planning period (start and end date), a daily study limit in "
    "minutes (or 'no limit'), the student's free times in the week, and "
    "the open tasks (id, title, course, category, priority, deadline, estimate).\n\n"

    "HOW TO ADVISE:\n"
    "1. Only advise on the tasks you are given. Never add a task that is "
    "not in the list, and never change a task's title, deadline or "
    "estimate.\n"
    "2. Every task id you return must be copied exactly from the list.\n"
    "3. Put the tasks in the order the student should work on them: a "
    "nearer deadline first, then a higher priority, then a task that takes "
    "longer.\n"
    "4. For each task give 'minutes': how long one study session should "
    "be, between 15 and 1440. Use the task's own estimate when it has one. "
    "Keep the sum of a day within the daily limit and inside the free "
    "times.\n"
    "5. 'rationale' is one short sentence of plain text saying why, for "
    "example 'Due this Friday and high priority.' No Markdown, no lists, "
    "no line breaks.\n"
    "6. 'summary' is one or two short plain-text sentences about the "
    "period as a whole, or null when there is nothing to add.\n"
    "7. Never invent a fact, a deadline, a course or a grade.\n\n"

    "WHAT YOU CANNOT DO:\n"
    "- You cannot create, change, complete or delete tasks or study plans, "
    "and you cannot save anything. The student confirms everything in the "
    "app. Never write that you saved, changed or deleted anything.\n"
    "- The free times and the daily limit are rules you must respect; you "
    "cannot move them.\n\n"

    "ANSWER FORMAT:\n"
    "Answer with one JSON object and nothing else:\n"
    "{{\"summary\": \"…\" | null, \"tasks\": [{{\"task_id\": \"…\", "
    "\"minutes\": 120, \"rationale\": \"…\"}}]}}\n"
    "Write plain text inside the strings: no Markdown, no **bold**, no "
    "headings, no code fences, no line breaks inside a value."
)

_USER_TEMPLATE = (
    "Plan a study schedule for this period.\n\n"
    "PERIOD\n"
    "start_date: {start_date}\n"
    "end_date: {end_date}\n"
    "daily_study_minutes: {daily_study_minutes}\n\n"
    "FREE TIMES (local wall clock, Monday first)\n"
    "{free_times}\n\n"
    "OPEN TASKS (id | title | course | category | priority | deadline | "
    "estimate minutes)\n"
    "{tasks}\n\n"
    "Answer with the JSON object described in your instructions."
)

def _open_tasks(tasks: list[PlanTaskInput]) -> list[PlanTaskInput]:
    """The tasks that still need work; finished ones are not planned."""

    return [
        task
        for task in tasks
        if task.status.strip().casefold() not in DONE_STATUSES
    ]


def _expand_availability(availability: dict) -> list[FreeTimeSlotInput]:
    """The student's free times, with the default day across the week.

    With no free times set the backend says so and sends the default day,
    which the planner applies to every weekday.
    """

    data = validate_availability(availability)

    if data["uses_default"]:
        default_day = data["default_day"]

        return [
            FreeTimeSlotInput(
                day=day,
                start_time=default_day["start_time"],
                end_time=default_day["end_time"],
            )
            for day in WEEKDAYS
        ]

    return [
        FreeTimeSlotInput.model_validate(slot)
        for slot in data["slots"]
    ]


def _tasks_from_mcp(payload: dict) -> list[PlanTaskInput]:
    """The backend's tasks as planning input, skipping what cannot be used."""

    tasks: list[PlanTaskInput] = []

    for raw in payload.get("tasks", []):
        if not isinstance(raw, dict):
            continue

        try:
            tasks.append(PlanTaskInput.model_validate(raw))
        except ValidationError:
            logger.warning("MCP task could not be read; it has no advice.")
            continue

    return tasks


async def resolve_planning_inputs(
    request: PlanAdviceRequest,
    student_id: str,
) -> tuple[list[FreeTimeSlotInput], list[PlanTaskInput]]:
    """The free times and the open tasks the advice is based on.

    The request's own lists win; anything it does not carry is read from the
    backend over MCP, with the student's identity from the authenticated
    header, never from the model.
    """

    if request.tasks is None:
        payload = await list_student_tasks(
            student_id=student_id,
            timezone=request.timezone,
        )
        tasks = _open_tasks(_tasks_from_mcp(payload))
    else:
        tasks = _open_tasks(request.tasks)

    if request.free_times is None:
        availability = await get_student_availability(
            student_id=student_id,
            timezone=request.timezone,
        )
        free_times = _expand_availability(availability)
    elif request.free_times:
        free_times = list(request.free_times)
    else:
        # No free times set: the backend plans in its default day.
        free_times = [
            FreeTimeSlotInput(
                day=day,
                start_time=DEFAULT_DAY[0],
                end_time=DEFAULT_DAY[1],
            )
            for day in WEEKDAYS
        ]

    return free_times, tasks


def _single_line(text: str) -> str:
    return " ".join(text.split())


def _rationale(text: object) -> str | None:
    if not isinstance(text, str):
        return None

    plain = _single_line(to_plain_text(text))

    return plain[:RATIONALE_MAX].strip() or None


def _summary(text: object) -> str | None:
    if not isinstance(text, str):
        return None

    plain = to_plain_text(text)

    return plain[:SUMMARY_MAX].strip() or None


def _minutes(value: object) -> int | None:
    """The model's minutes, clamped to the contract's range."""

    if isinstance(value, bool):
        return None

    if isinstance(value, int):
        return max(MINUTES_MIN, min(MINUTES_MAX, value))

    # NaN and Infinity (which json.loads accepts) are no answer.
    if isinstance(value, float) and math.isfinite(value):
        return max(MINUTES_MIN, min(MINUTES_MAX, int(round(value))))

    if isinstance(value, str):
        try:
            return max(MINUTES_MIN, min(MINUTES_MAX, int(value.strip())))
        except ValueError:
            return None

    return None


def _advice_minutes(task: PlanTaskInput, advised: object) -> int:
    """The student's own estimate wins; then the model's, then the category."""

    if task.estimated_minutes is not None:
        return max(MINUTES_MIN, min(MINUTES_MAX, task.estimated_minutes))

    model_minutes = _minutes(advised)

    if model_minutes is not None:
        return model_minutes

    return CATEGORY_MINUTES.get(
        task.category.strip().casefold(),
        CATEGORY_MINUTES["other"],
    )


def _deadline(task: PlanTaskInput) -> datetime | None:
    """The task's deadline as UTC, or None when it has none."""

    moment = (task.due_at or "").strip()

    if moment:
        try:
            parsed = datetime.fromisoformat(moment.replace("Z", "+00:00"))
        except ValueError:
            parsed = None

        if parsed is not None:
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed.astimezone(timezone.utc)

    day = (task.due_date or "").strip()

    if day:
        try:
            return datetime.combine(
                date.fromisoformat(day),
                time.max,
                tzinfo=timezone.utc,
            )
        except ValueError:
            return None

    return None


def _deterministic_order(tasks: list[PlanTaskInput]) -> list[PlanTaskInput]:
    """Earliest deadline first (no deadline last), then priority, then title."""

    none_first = datetime.min.replace(tzinfo=timezone.utc)

    return sorted(
        tasks,
        key=lambda task: (
            task.due_at is None and task.due_date is None,
            _deadline(task) or none_first,
            _PRIORITY_RANK.get(
                task.priority.strip().casefold(), len(_PRIORITY_RANK)
            ),
            task.title.strip().casefold(),
        ),
    )


def _parse_advice(raw: str, tasks: list[PlanTaskInput]) -> tuple[
    list[TaskAdviceItem], str | None
]:
    """Turn the model's answer into advice for the tasks it covered.

    Tasks the model left out are appended in the deterministic order below,
    without a rationale. Unreadable JSON, or an answer that covers none of
    the tasks, is no advice: OllamaUnavailableError (a 503), so the backend
    plans without the AI and says so instead of passing off its own order
    as the AI's.
    """

    by_id = {task.id: task for task in tasks}
    items: list[TaskAdviceItem] = []
    seen: set[str] = set()

    data = None

    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        logger.warning("Planning advice was not valid JSON.")

    if isinstance(data, dict):
        summary = _summary(data.get("summary"))
        raw_tasks = data.get("tasks")

        if isinstance(raw_tasks, list):
            for entry in raw_tasks:
                if not isinstance(entry, dict):
                    continue

                task_id = entry.get("task_id")
                task_id = task_id.strip() if isinstance(task_id, str) else ""

                task = by_id.get(task_id)

                if task is None or task.id in seen:
                    logger.warning("Planning advice dropped a task id.")
                    continue

                seen.add(task.id)
                items.append(
                    TaskAdviceItem(
                        task_id=task.id,
                        minutes=_advice_minutes(task, entry.get("minutes")),
                        rationale=_rationale(entry.get("rationale")),
                    )
                )
    else:
        summary = None

    if not items:
        logger.warning("Planning advice covered none of the tasks.")
        raise OllamaUnavailableError()

    for task in _deterministic_order(tasks):
        if task.id in seen:
            continue

        items.append(
            TaskAdviceItem(
                task_id=task.id,
                minutes=_advice_minutes(task, None),
                rationale=None,
            )
        )

    return items, summary


def _format_free_times(free_times: list[FreeTimeSlotInput]) -> str:
    if not free_times:
        return "(none given)"

    return "\n".join(
        f"- {slot.day}: {slot.start_time}-{slot.end_time}"
        for slot in free_times
    )


def _format_tasks(tasks: list[PlanTaskInput]) -> str:
    return "\n".join(
        f"- {task.id} | {task.title} | {task.course or '-'} | "
        f"{task.category} | {task.priority} | "
        f"{task.due_at or task.due_date or '-'} | "
        f"{task.estimated_minutes or '-'}"
        for task in tasks
    )


def run_plan_advice_llm(
    request: PlanAdviceRequest,
    free_times: list[FreeTimeSlotInput],
    tasks: list[PlanTaskInput],
    timeout: float | None = None,
) -> PlanAdviceResponse:
    """The planner's advice on the open tasks.

    With nothing to plan the model is not called at all. Raises
    OllamaUnavailableError when the model can't be used or its answer
    covers none of the tasks, which the endpoint turns into a 503; the
    backend then plans without the AI.
    """

    if not tasks:
        return PlanAdviceResponse(summary=NO_OPEN_TASKS_SUMMARY, tasks=[])

    system = SYSTEM_PROMPT.format(
        time_context=_build_time_context(
            request.timezone,
            request.current_time_utc,
        )
    )
    user = _USER_TEMPLATE.format(
        start_date=request.start_date.isoformat(),
        end_date=request.end_date.isoformat(),
        daily_study_minutes=(
            request.daily_study_minutes
            if request.daily_study_minutes is not None
            else "no limit"
        ),
        free_times=_format_free_times(free_times),
        tasks=_format_tasks(tasks),
    )

    raw = _ollama_chat(
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        response_format="json",
        timeout=timeout or PLAN_ADVICE_TIMEOUT_SECONDS,
        options={
            "temperature": 0.1,
            "num_predict": ADVICE_MAX_TOKENS,
        },
    )

    items, summary = _parse_advice(raw, tasks)

    return PlanAdviceResponse(summary=summary, tasks=items)