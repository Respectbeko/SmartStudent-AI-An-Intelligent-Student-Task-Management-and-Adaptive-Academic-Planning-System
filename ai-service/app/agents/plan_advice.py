"""Sprint 3: planning advice for a study plan (contract v0.5, decision 7).

The backend asks which of the student's open tasks to work on first and for
how long. This module gathers the inputs (the request's, or the backend's own
tasks and free times over MCP), asks the model once, and then normalises the
answer into the contract's shape.

The model's answer is untrusted input: unknown or repeated task ids are
dropped, minutes are clamped, texts are de-marked-down and cut, and any task
the model forgot is appended in a deterministic order without a rationale
or minutes (the backend then shows its own deadline text and uses its own
estimate). Rationales and summaries that name a date, a weekday, a time, a number
or a wrong priority are dropped, because the small model often gets them
wrong. An answer with no usable
task at all is no advice: a 503, so the backend plans by itself and tells
the student so.
"""

import json
import logging
import math
import re
from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo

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

# The backend's own minutes for a task without an estimate
# (backend/app/planner.py FALLBACK_MINUTES). The model must give a number for
# every task, so for one without an estimate it often guessed the minimum
# (15 minutes for a high-priority midterm). Advice below these is dropped and
# the backend's fallback applies instead.
FALLBACK_MINUTES = {"high": 180, "medium": 120, "low": 60}

DONE_STATUSES = frozenset({"done"})

# The backend's planner uses this day when the student has set no free times
# (MCP get_availability "default_day"); the backend then sends free_times [].
DEFAULT_DAY = ("09:00", "21:00")

NO_OPEN_TASKS_SUMMARY = "No open tasks need scheduling in this period."

# A text from the model that names a date, a weekday, a time or any number
# is dropped: on qwen2.5:3b these were often wrong (a Thursday deadline
# became "due this Friday"). The backend then shows its own deadline text,
# and the summary falls back to the suggested order.
_DATE_WORDS = re.compile(
    r"\d"
    r"|\b(?:mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)(?:day)?\b"
    r"|\b(?:wednesday|saturday)\b"
    r"|\b(?:jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)\b"
    r"|\b(?:january|february|march|april|june|july|august|september"
    r"|october|november|december)\b"
    r"|\b(?:today|tonight|tomorrow|yesterday|weekend|midnight|noon)\b"
    r"|\b(?:this|next|last|coming)\s+(?:week|month)\b",
    re.IGNORECASE,
)

# The model also misstates priorities ("highest priority" for a low one).
# A rationale may name only its own task's priority; a summary, which can't
# be matched to one task, may name none.
_PRIORITY_WORDS = re.compile(
    r"\b(high|higher|highest|medium|mid|middle|low|lower|lowest|top|urgent)\b"
    r"(?:\s+|-)priority\b|\bpriority\s+(high|medium|mid|low)\b",
    re.IGNORECASE,
)
_PRIORITY_OF_WORD = {
    "high": "high", "higher": "high", "highest": "high", "top": "high",
    "urgent": "high", "medium": "medium", "mid": "medium",
    "middle": "medium", "low": "low", "lower": "low", "lowest": "low",
}

# Deadline comparisons the model got wrong ("no deadline" for a task that
# has one, "earliest deadline" for a later one). A rationale keeps one only
# if it holds among the tasks being planned.
_FIRST_DEADLINE = re.compile(
    r"\b(?:earliest|closest|nearest|soonest|first|next)\s+deadline\b"
    r"|\bdue\s+(?:first|soonest)\b",
    re.IGNORECASE,
)
_LAST_DEADLINE = re.compile(
    r"\b(?:latest|farthest|furthest|last)\s+deadline\b",
    re.IGNORECASE,
)
_NO_DEADLINE = re.compile(r"\bno\s+(?:set\s+)?deadline\b", re.IGNORECASE)
_DUE = re.compile(r"\b(?:due|overdue)\b", re.IGNORECASE)

# Titles named in the fallback summary.
SUMMARY_TITLES_MAX = 3

# The answer has one entry per task (about 50 tokens each), so the token
# limit grows with the list; capped so a long list still ends in time (or
# fails cleanly, and the backend plans by itself).
ADVICE_BASE_TOKENS = 200
ADVICE_TOKENS_PER_TASK = 60
ADVICE_MAX_TOKENS = 4096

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
    "2. Return every task in the list exactly once, with its id copied "
    "exactly. Never leave a task out because time looks short: the app "
    "decides what fits.\n"
    "3. Put the tasks in the order the student should work on them: a "
    "nearer deadline first, then a higher priority, then a task that takes "
    "longer.\n"
    "4. For each task give 'minutes': the total study time the task "
    "needs in this period, between 15 and 1440. The app splits it into "
    "sessions of at most 90 minutes with breaks, so do not give the length "
    "of one session. Use the task's own estimate when it has one; "
    "otherwise judge from the category and priority.\n"
    "5. 'rationale' is one short sentence of plain text saying why the "
    "task comes at this place, for example its priority, its category or "
    "which deadline comes first. Name a task's priority only exactly as "
    "it is listed. No Markdown, no lists, no line breaks.\n"
    "6. 'summary' is always two or three short plain-text sentences about "
    "the period as a whole: what to start with and what follows, by "
    "title. Do not mention priorities in it.\n"
    "7. Never write a date, a weekday, a time of day or any number in "
    "'rationale' or 'summary': the app shows each deadline itself.\n"
    "8. Never invent a fact, a deadline, a course or a grade.\n\n"

    "WHAT YOU CANNOT DO:\n"
    "- You cannot create, change, complete or delete tasks or study plans, "
    "and you cannot save anything. The student confirms everything in the "
    "app. Never write that you saved, changed or deleted anything.\n"
    "- The free times and the daily limit are rules you must respect; you "
    "cannot move them.\n\n"

    "ANSWER FORMAT:\n"
    "Answer with one JSON object and nothing else:\n"
    "{{\"tasks\": [{{\"task_id\": \"…\", \"minutes\": …, "
    "\"rationale\": \"…\"}}, …one entry for every task…], "
    "\"summary\": \"…\"}}\n"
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
    "OPEN TASKS (id | title | course | category | priority | deadline in "
    "the student's local time | estimate minutes)\n"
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


def _names_a_date(text: str) -> bool:
    return _DATE_WORDS.search(text) is not None


def _misstates_priority(text: str, priority: str | None) -> bool:
    """True when the text names a priority other than `priority` (None: any
    priority named counts)."""

    for match in _PRIORITY_WORDS.finditer(text):
        word = (match.group(1) or match.group(2)).casefold()

        if priority is None:
            return True

        if _PRIORITY_OF_WORD[word] != priority.strip().casefold():
            return True

    return False


def _misstates_deadline(
    text: str,
    task: PlanTaskInput,
    tasks: list[PlanTaskInput],
) -> bool:
    """True when the text compares the task's deadline wrongly."""

    own = _deadline(task)

    if _NO_DEADLINE.search(text) and own is not None:
        return True

    # "Medium priority task due next" for a task without a deadline.
    if own is None and _DUE.search(text):
        return True

    claims_first = _FIRST_DEADLINE.search(text) is not None
    claims_last = _LAST_DEADLINE.search(text) is not None

    if not (claims_first or claims_last):
        return False

    if own is None:
        return True

    deadlines = [d for d in (_deadline(t) for t in tasks) if d is not None]

    if claims_first and own != min(deadlines):
        return True

    return claims_last and own != max(deadlines)


def _rationale(
    text: object,
    task: PlanTaskInput,
    tasks: list[PlanTaskInput],
) -> str | None:
    if not isinstance(text, str):
        return None

    plain = _single_line(to_plain_text(text))

    if _names_a_date(plain):
        logger.info("Planning advice dropped a rationale naming a date.")
        return None

    if _misstates_priority(plain, task.priority):
        logger.info("Planning advice dropped a rationale's priority.")
        return None

    if _misstates_deadline(plain, task, tasks):
        logger.info("Planning advice dropped a rationale's deadline.")
        return None

    plain = plain[:RATIONALE_MAX].strip()

    # The model sometimes starts in lower case ("highest priority exam").
    return plain[:1].upper() + plain[1:] or None


def _summary(text: object) -> str | None:
    if not isinstance(text, str):
        return None

    plain = to_plain_text(text)

    if (
        _names_a_date(plain)
        or _misstates_priority(plain, None)
        or _FIRST_DEADLINE.search(plain)
        or _LAST_DEADLINE.search(plain)
        or _NO_DEADLINE.search(plain)
    ):
        logger.info("Planning advice dropped a summary naming a date.")
        return None

    return plain[:SUMMARY_MAX].strip() or None


def _fallback_summary(
    items: list[TaskAdviceItem],
    tasks: list[PlanTaskInput],
) -> str:
    """The suggested order in words, when the model gave no usable summary."""

    titles = {task.id: task.title for task in tasks}
    named = [titles[item.task_id] for item in items[:SUMMARY_TITLES_MAX]]
    rest = len(items) - len(named)

    if len(named) == 1:
        text = f"Start with {named[0]}."
    else:
        text = f"Start with {named[0]}, then {', then '.join(named[1:])}"
        text += f", and {rest} more." if rest else "."

    return text[:SUMMARY_MAX]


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


def _advice_minutes(task: PlanTaskInput, advised: object) -> int | None:
    """The total minutes the task needs: the student's own estimate wins,
    then the model's. None when neither gives one, or when the model's is
    below the backend's fallback for the task's priority, so the backend
    uses its own fallback instead of a number the model guessed."""

    if task.estimated_minutes is not None:
        return max(MINUTES_MIN, min(MINUTES_MAX, task.estimated_minutes))

    minutes = _minutes(advised)
    floor = FALLBACK_MINUTES.get(task.priority.strip().casefold())

    if minutes is not None and floor is not None and minutes < floor:
        logger.info("Planning advice dropped minutes below the fallback.")
        return None

    return minutes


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


# Shared with the chat workflow's Task Agent (app/agents/workflow.py).
open_tasks = _open_tasks
tasks_from_mcp = _tasks_from_mcp
deterministic_order = _deterministic_order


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
                        rationale=_rationale(entry.get("rationale"), task, tasks),
                    )
                )
    else:
        summary = None

    if not items:
        logger.warning("Planning advice covered none of the tasks.")
        raise OllamaUnavailableError()

    advised = len(items)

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

    if summary is None:
        # Named in the model's order; tasks it left out aren't its advice.
        summary = _fallback_summary(items[:advised], tasks)

    return items, summary


def _format_free_times(free_times: list[FreeTimeSlotInput]) -> str:
    if not free_times:
        return "(none given)"

    return "\n".join(
        f"- {slot.day}: {slot.start_time}-{slot.end_time}"
        for slot in free_times
    )


def _answer_schema(tasks: list[PlanTaskInput]) -> dict:
    """The answer's JSON schema for Ollama's structured output.

    Without it qwen2.5:3b often stopped after one or two tasks. The ids are
    an enum and the list has one entry per task, so the model can neither
    invent an id nor leave a task out. "tasks" comes before "summary": with
    the summary first, the rationales misstated deadlines more often.
    """

    return {
        "type": "object",
        "properties": {
            "tasks": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "task_id": {
                            "type": "string",
                            "enum": [task.id for task in tasks],
                        },
                        "minutes": {"type": "integer"},
                        "rationale": {"type": "string"},
                    },
                    "required": ["task_id", "minutes", "rationale"],
                },
                "minItems": len(tasks),
                "maxItems": len(tasks),
            },
            "summary": {"type": "string"},
        },
        "required": ["tasks", "summary"],
    }


def _local_deadline(task: PlanTaskInput, zone: ZoneInfo) -> str:
    """The deadline with its weekday in the student's zone, so the model
    orders by the day the student sees (a UTC time can be a day off)."""

    moment = (task.due_at or "").strip()

    if moment:
        try:
            parsed = datetime.fromisoformat(moment.replace("Z", "+00:00"))
        except ValueError:
            return moment

        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)

        return parsed.astimezone(zone).strftime("%A %Y-%m-%d %H:%M")

    day = (task.due_date or "").strip()

    if day:
        try:
            return date.fromisoformat(day).strftime("%A %Y-%m-%d")
        except ValueError:
            return day

    return "no deadline"


def _format_tasks(tasks: list[PlanTaskInput], zone: ZoneInfo) -> str:
    return "\n".join(
        f"- {task.id} | {task.title} | {task.course or '-'} | "
        f"{task.category} | {task.priority} | "
        f"{_local_deadline(task, zone)} | "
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
        # Listed in the backend's own order: the small model tends to
        # keep the list's order, and this one is safe for deadlines.
        tasks=_format_tasks(
            _deterministic_order(tasks), ZoneInfo(request.timezone)
        ),
    )

    raw = _ollama_chat(
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        response_format=_answer_schema(tasks),
        timeout=timeout or PLAN_ADVICE_TIMEOUT_SECONDS,
        options={
            "temperature": 0.1,
            "num_predict": min(
                ADVICE_MAX_TOKENS,
                ADVICE_BASE_TOKENS + ADVICE_TOKENS_PER_TASK * len(tasks),
            ),
        },
    )

    items, summary = _parse_advice(raw, tasks)

    return PlanAdviceResponse(summary=summary, tasks=items)