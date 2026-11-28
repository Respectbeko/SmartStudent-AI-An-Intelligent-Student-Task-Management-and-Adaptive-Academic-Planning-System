"""The study-plan scheduler (contract v0.5, "Backend decisions (v0.5)", decision 7).

**The backend schedules, the AI advises.** The AI service may suggest an order,
the minutes each task needs and a rationale (`PlanAdvice`); this module alone
places the sessions and enforces every rule:

- sessions last at most SESSION_MAX_MINUTES, with BREAK_MINUTES after each,
  and at least SESSION_MIN_MINUTES unless the whole task needs less;
- sessions don't overlap and lie inside the plan's period, inside the
  student's free times (local wall-clock times; without any, 09:00–21:00 every
  day), never in the past, within the daily limit, and end before the task's
  deadline;
- what doesn't fit is reported in `unscheduled`, with a student-readable reason.

Placement is greedy in time order: each free stretch goes to the first task in
the planning order that still needs time and whose deadline allows it. The
default order is earliest deadline first (no deadline last), then priority.
The AI's order is used only if it leaves no more time of tasks *with a
deadline* unplanned than the default order, so poor advice can't make a task
miss its deadline. (Time of tasks without one may be traded: an extra break
in the AI's order shouldn't throw away its advice.)

Everything here is pure (no database, no clock), so it is tested directly.
"""

import math
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from app.models import TaskPriority

SESSION_MAX_MINUTES = 90
SESSION_MIN_MINUTES = 30  # see _session_length: no shorter session, no shorter rest
BREAK_MINUTES = 15
# Needed minutes are rounded up to this step.
MINUTES_STEP = 15
# Without an estimate (contract v0.5, decision 6).
FALLBACK_MINUTES = {TaskPriority.HIGH: 180, TaskPriority.MEDIUM: 120, TaskPriority.LOW: 60}
# Without any free times (contract v0.5, request rules).
DEFAULT_DAY = (time(9, 0), time(21, 0))

_PRIORITY_RANK = {TaskPriority.HIGH: 0, TaskPriority.MEDIUM: 1, TaskPriority.LOW: 2}
_WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


@dataclass(frozen=True)
class PlanTask:
    id: uuid.UUID
    title: str
    due_at: datetime | None
    due_date_only: bool
    priority: TaskPriority
    estimated_minutes: int | None
    created_at: datetime


@dataclass(frozen=True)
class FreeSlot:
    """A weekly free time in local wall-clock time. `weekday`: 0 = Monday."""

    weekday: int
    start: time
    end: time


@dataclass(frozen=True)
class TaskAdvice:
    task_id: uuid.UUID
    minutes: int | None  # already clamped to 15–1440
    rationale: str | None


@dataclass(frozen=True)
class PlanAdvice:
    """The AI's advice, already checked: only known task ids, in its order."""

    tasks: list[TaskAdvice]
    summary: str | None


@dataclass(frozen=True)
class PlannedSession:
    task_id: uuid.UUID
    title: str
    start_at: datetime
    end_at: datetime
    rationale: str | None


@dataclass(frozen=True)
class Unplanned:
    task_id: uuid.UUID
    title: str
    reason: str


@dataclass
class Schedule:
    sessions: list[PlannedSession] = field(default_factory=list)
    unscheduled: list[Unplanned] = field(default_factory=list)
    # True when the AI's order was used, False when the default order was.
    followed_ai_order: bool = False
    unplanned_minutes: int = 0


@dataclass(frozen=True)
class _Stretch:
    """A free stretch of time on one local date, in UTC."""

    day: date
    start: datetime
    end: datetime


def needed_minutes(task: PlanTask, advised: int | None = None) -> int:
    """The student's own estimate if the task has one ("the student decides"),
    else the AI's minutes, else the priority's fallback; rounded up to MINUTES_STEP."""
    minutes = task.estimated_minutes or advised or FALLBACK_MINUTES[task.priority]
    return math.ceil(minutes / MINUTES_STEP) * MINUTES_STEP


def default_order(tasks: Iterable[PlanTask]) -> list[PlanTask]:
    far_future = datetime.max.replace(tzinfo=timezone.utc)
    return sorted(
        tasks,
        key=lambda t: (
            t.due_at is None,
            t.due_at or far_future,
            _PRIORITY_RANK[t.priority],
            t.created_at,
            t.id,
        ),
    )


def _ceil_to_step(instant: datetime) -> datetime:
    """The next MINUTES_STEP boundary (UTC), so sessions start at tidy times."""
    instant = instant.astimezone(timezone.utc).replace(second=0, microsecond=0) + (
        timedelta(minutes=1) if instant.second or instant.microsecond else timedelta()
    )
    extra = (-instant.minute) % MINUTES_STEP
    return instant + timedelta(minutes=extra)


def free_stretches(
    start_date: date,
    end_date: date,
    zone: ZoneInfo,
    slots: Sequence[FreeSlot],
    now: datetime,
) -> list[_Stretch]:
    """The free stretches of the period in UTC, earliest first, none in the past."""
    by_day: dict[int, list[tuple[time, time]]] = {}
    for slot in slots:
        by_day.setdefault(slot.weekday, []).append((slot.start, slot.end))
    earliest = _ceil_to_step(now)

    stretches = []
    for offset in range((end_date - start_date).days + 1):
        day = start_date + timedelta(days=offset)
        # With free times set, a day without any has no study time.
        times = by_day.get(day.weekday(), []) if slots else [DEFAULT_DAY]
        for start_time, end_time in sorted(times):
            try:
                start = datetime.combine(day, start_time, tzinfo=zone).astimezone(timezone.utc)
                end = datetime.combine(day, end_time, tzinfo=zone).astimezone(timezone.utc)
            except OverflowError:  # past the end of the calendar (year 9999)
                continue
            start = max(start, earliest)
            if end > start:
                stretches.append(_Stretch(day, start, end))
    return sorted(stretches, key=lambda s: s.start)


def _local_midnight(day: date, zone: ZoneInfo, *, default: datetime) -> datetime:
    try:
        return datetime.combine(day, time(0), tzinfo=zone).astimezone(timezone.utc)
    except OverflowError:
        return default


def _minutes_between(start: datetime, end: datetime) -> int:
    return int((end - start).total_seconds() // 60)


def _session_length(left: int, room: float) -> int:
    """Minutes of a task's next session, given the minutes it still needs
    (`left`) and the time available here (`room`); 0 if none should go here.

    A session is never shorter than SESSION_MIN_MINUTES (unless it finishes a
    task that needs less in all) and never leaves less than that behind, so
    there are no 15-minute leftovers: 105 min become 75 + 30, not 90 + 15.
    """
    length = int(min(SESSION_MAX_MINUTES, left, room))
    if length <= 0 or length == left:
        return max(length, 0)
    if left - length < SESSION_MIN_MINUTES:
        length = left - SESSION_MIN_MINUTES
    return length if length >= SESSION_MIN_MINUTES else 0


def _place(
    order: Sequence[PlanTask],
    needs: dict[uuid.UUID, int],
    stretches: Sequence[_Stretch],
    daily_limit: int | None,
) -> tuple[list[tuple[PlanTask, datetime, datetime]], dict[uuid.UUID, int]]:
    remaining = dict(needs)
    used_per_day: dict[date, int] = {}
    placed: list[tuple[PlanTask, datetime, datetime]] = []
    # The break also holds across free times that touch or lie close together
    # (09:00–12:00 and 12:00–13:00): the next session waits for it.
    rested_at: datetime | None = None
    for stretch in stretches:
        cursor = stretch.start if rested_at is None else max(stretch.start, rested_at)
        while cursor < stretch.end:
            left_today = (
                daily_limit - used_per_day.get(stretch.day, 0) if daily_limit is not None else math.inf
            )
            chosen = None
            # A task whose deadline has passed gets no time: its end_cap is in the past.
            for task in order:
                left = remaining[task.id]
                if left <= 0:
                    continue
                end_cap = stretch.end if task.due_at is None else min(stretch.end, task.due_at)
                length = _session_length(left, min(_minutes_between(cursor, end_cap), left_today))
                if length > 0:
                    chosen = (task, length)
                    break
            if chosen is None:
                break
            task, length = chosen
            end = cursor + timedelta(minutes=length)
            placed.append((task, cursor, end))
            remaining[task.id] -= length
            used_per_day[stretch.day] = used_per_day.get(stretch.day, 0) + length
            cursor = rested_at = end + timedelta(minutes=BREAK_MINUTES)
    return placed, remaining


def format_minutes(minutes: int) -> str:
    hours, rest = divmod(minutes, 60)
    if hours and rest:
        return f"{hours} h {rest} min"
    if hours:
        return f"{hours} h"
    return f"{rest} min"


def _local(instant: datetime, zone: ZoneInfo) -> datetime:
    return instant.astimezone(zone)


def deadline_text(task: PlanTask, zone: ZoneInfo) -> str:
    if task.due_at is None:
        return "No deadline."
    local = _local(task.due_at, zone)
    day = f"{_WEEKDAYS[local.weekday()]}, {_MONTHS[local.month - 1]} {local.day}"
    if task.due_date_only:
        return f"Due {day}."
    return f"Due {day}, {local:%H:%M}."


def _free_gaps(stretches: Sequence[_Stretch], placed: Sequence[tuple[PlanTask, datetime, datetime]]) -> list[_Stretch]:
    """The free time no session (or the break after it) took."""
    busy = sorted((start, end + timedelta(minutes=BREAK_MINUTES)) for _, start, end in placed)
    gaps = []
    for stretch in stretches:
        cursor = stretch.start
        for start, end in busy:
            if end <= cursor or start >= stretch.end:
                continue
            if start > cursor:
                gaps.append(_Stretch(stretch.day, cursor, start))
            cursor = max(cursor, end)
        if cursor < stretch.end:
            gaps.append(_Stretch(stretch.day, cursor, stretch.end))
    return gaps


def _nothing_planned_text(
    task: PlanTask, need: int, gaps: Sequence[_Stretch], daily_limit: int | None, where: str
) -> str:
    """Why none of the task's time was planned. Free time may be left that is too
    short for a session: 45 minutes can't be split into pieces of at least
    SESSION_MIN_MINUTES, so 30-minute free times can't take them."""
    any_left = False
    for gap in gaps:
        end = gap.end if task.due_at is None else min(gap.end, task.due_at)
        minutes = _minutes_between(gap.start, end)
        if minutes <= 0:
            continue
        any_left = True
        # Long enough for a session, yet unused: only the daily limit stops that.
        if daily_limit is not None and _session_length(need, minutes) > 0:
            return f"Needs about {format_minutes(need)}, but the daily study limit left no room for it {where}."
    if any_left:
        return f"Needs about {format_minutes(need)}, but the free time left {where} was too short for it."
    return f"Needs about {format_minutes(need)}, but no free time was left {where}."


def _reason(
    task: PlanTask,
    need: int,
    left: int,
    period_start: datetime,
    period_end: datetime,
    now: datetime,
    gaps: Sequence[_Stretch],
    daily_limit: int | None,
) -> str:
    if task.due_at is not None and task.due_at <= now:
        return "The deadline has already passed."
    if task.due_at is not None and task.due_at <= period_start:
        return "The deadline is before this plan starts."
    where = "before the deadline" if task.due_at is not None and task.due_at < period_end else "in this period"
    planned = need - left
    if planned <= 0:
        return _nothing_planned_text(task, need, gaps, daily_limit, where)
    return f"Needs about {format_minutes(need)}, but only {format_minutes(planned)} fit {where}."


def _deadline_shortfall(tasks: Sequence[PlanTask], remaining: dict[uuid.UUID, int]) -> int:
    """Unplanned minutes of the tasks that have a deadline."""
    return sum(remaining[t.id] for t in tasks if t.due_at is not None)


def schedule(
    tasks: Sequence[PlanTask],
    *,
    start_date: date,
    end_date: date,
    zone: ZoneInfo,
    now: datetime,
    free_slots: Sequence[FreeSlot],
    daily_limit: int | None,
    advice: PlanAdvice | None = None,
) -> Schedule:
    advised = {a.task_id: a for a in advice.tasks} if advice is not None else {}
    needs = {t.id: needed_minutes(t, advised[t.id].minutes if t.id in advised else None) for t in tasks}
    stretches = free_stretches(start_date, end_date, zone, free_slots, now)

    by_default = default_order(tasks)
    placed, remaining = _place(by_default, needs, stretches, daily_limit)
    followed_ai = False
    if advice is not None and advice.tasks:
        by_id = {t.id: t for t in tasks}
        ai_ids = [a.task_id for a in advice.tasks if a.task_id in by_id]
        ai_order = [by_id[i] for i in ai_ids] + [t for t in by_default if t.id not in set(ai_ids)]
        ai_placed, ai_remaining = _place(ai_order, needs, stretches, daily_limit)
        if _deadline_shortfall(tasks, ai_remaining) <= _deadline_shortfall(tasks, remaining):
            placed, remaining, followed_ai = ai_placed, ai_remaining, True

    result = Schedule(followed_ai_order=followed_ai, unplanned_minutes=sum(remaining.values()))
    for task, start, end in sorted(placed, key=lambda item: item[1]):
        rationale = advised[task.id].rationale if task.id in advised else None
        result.sessions.append(
            PlannedSession(task.id, task.title, start, end, rationale or deadline_text(task, zone))
        )
    latest = datetime.max.replace(tzinfo=timezone.utc)
    period_start = _local_midnight(start_date, zone, default=latest)
    period_end = latest if end_date == date.max else _local_midnight(end_date + timedelta(days=1), zone, default=latest)
    gaps = _free_gaps(stretches, placed)
    for task in by_default:
        if remaining[task.id] > 0:
            reason = _reason(
                task, needs[task.id], remaining[task.id], period_start, period_end, now, gaps, daily_limit
            )
            result.unscheduled.append(Unplanned(task.id, task.title, reason))
    return result
