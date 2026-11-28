"""The study-plan scheduler (app/planner.py, contract v0.5 decision 7)."""

import uuid
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from app.models import TaskPriority
from app.planner import (
    BREAK_MINUTES,
    SESSION_MAX_MINUTES,
    SESSION_MIN_MINUTES,
    FreeSlot,
    PlanAdvice,
    PlannedSession,
    PlanTask,
    Schedule,
    TaskAdvice,
    format_minutes,
    needed_minutes,
    schedule,
)

ISTANBUL = ZoneInfo("Europe/Istanbul")  # UTC+3 all year
BERLIN = ZoneInfo("Europe/Berlin")
MONDAY = date(2026, 11, 30)
# Sunday evening before the plan: nothing is in the past yet.
BEFORE = datetime(2026, 11, 29, 18, 0, tzinfo=timezone.utc)
CREATED = datetime(2026, 11, 1, tzinfo=timezone.utc)


def task(
    title: str = "Essay",
    *,
    due: datetime | None = None,
    minutes: int | None = None,
    priority: TaskPriority = TaskPriority.MEDIUM,
    date_only: bool = False,
    created: datetime = CREATED,
) -> PlanTask:
    return PlanTask(uuid.uuid4(), title, due, date_only, priority, minutes, created)


def local(day: date, hour: int, minute: int = 0, zone: ZoneInfo = ISTANBUL) -> datetime:
    return datetime.combine(day, time(hour, minute), tzinfo=zone).astimezone(timezone.utc)


def plan(tasks: list[PlanTask], days: int = 7, **kwargs: object) -> Schedule:
    options: dict[str, object] = {
        "start_date": MONDAY,
        "end_date": MONDAY + timedelta(days=days - 1),
        "zone": ISTANBUL,
        "now": BEFORE,
        "free_slots": [],
        "daily_limit": None,
    }
    options.update(kwargs)
    return schedule(tasks, **options)  # type: ignore[arg-type]


def assert_rules(result: Schedule, tasks: list[PlanTask]) -> None:
    """The rules every plan keeps: 30–90 min (shorter only as a task's only session), a 15-min
    break after each, no overlap, before the deadline."""
    by_id = {t.id: t for t in tasks}
    sessions = sorted(result.sessions, key=lambda s: s.start_at)
    for session in sessions:
        assert session.end_at > session.start_at
        assert session.end_at - session.start_at <= timedelta(minutes=SESSION_MAX_MINUTES)
        length = session.end_at - session.start_at
        if length < timedelta(minutes=SESSION_MIN_MINUTES):
            # Only a task that needs less than that in all gets a shorter session.
            assert [s for s in sessions if s.task_id == session.task_id] == [session], session
        due = by_id[session.task_id].due_at
        assert due is None or session.end_at <= due
    for earlier, later in zip(sessions, sessions[1:]):
        assert later.start_at >= earlier.end_at + timedelta(minutes=BREAK_MINUTES)


def minutes_for(result: Schedule, planned: PlanTask) -> int:
    return sum(
        int((s.end_at - s.start_at).total_seconds() // 60) for s in result.sessions if s.task_id == planned.id
    )


def test_without_free_times_sessions_fill_0900_to_2100_with_breaks() -> None:
    essay = task(minutes=240)
    result = plan([essay])

    assert_rules(result, [essay])
    assert [(s.start_at, s.end_at) for s in result.sessions] == [
        (local(MONDAY, 9), local(MONDAY, 10, 30)),
        (local(MONDAY, 10, 45), local(MONDAY, 12, 15)),
        (local(MONDAY, 12, 30), local(MONDAY, 13, 30)),
    ]
    assert result.unscheduled == []


def test_sessions_stay_inside_the_free_times_on_their_weekdays_only() -> None:
    # Monday 18:00–20:15 and Wednesday 10:00–11:00; Tuesday has none.
    slots = [FreeSlot(0, time(18), time(20, 15)), FreeSlot(2, time(10), time(11))]
    essay = task(minutes=300)
    result = plan([essay], free_slots=slots)

    assert_rules(result, [essay])
    assert [(s.start_at, s.end_at) for s in result.sessions] == [
        (local(MONDAY, 18), local(MONDAY, 19, 30)),
        (local(MONDAY, 19, 45), local(MONDAY, 20, 15)),
        (local(MONDAY + timedelta(days=2), 10), local(MONDAY + timedelta(days=2), 11)),
    ]
    assert result.unscheduled[0].reason == "Needs about 5 h, but only 3 h fit in this period."


def test_free_times_repeat_every_week_and_the_rest_is_unscheduled() -> None:
    slots = [FreeSlot(0, time(18), time(19))]
    essay = task(minutes=180)
    result = plan([essay], days=8, free_slots=slots)  # two Mondays

    assert [s.start_at for s in result.sessions] == [local(MONDAY, 18), local(MONDAY + timedelta(days=7), 18)]
    (left,) = result.unscheduled
    assert left.task_id == essay.id
    assert left.reason == "Needs about 3 h, but only 2 h fit in this period."


def test_the_daily_limit_holds_on_every_local_day() -> None:
    essay = task(minutes=600)
    result = plan([essay], days=3, daily_limit=120)

    per_day: dict[date, int] = {}
    for session in result.sessions:
        day = session.start_at.astimezone(ISTANBUL).date()
        per_day[day] = per_day.get(day, 0) + int((session.end_at - session.start_at).total_seconds() // 60)
    assert per_day == {MONDAY + timedelta(days=i): 120 for i in range(3)}
    assert result.unscheduled[0].reason == "Needs about 10 h, but only 6 h fit in this period."


def test_sessions_end_before_the_deadline_and_the_rest_is_reported() -> None:
    due = local(MONDAY, 12)
    lab = task("Lab", due=due, minutes=240)
    result = plan([lab])

    assert_rules(result, [lab])
    assert result.sessions[-1].end_at <= due
    assert minutes_for(result, lab) == 165  # 09:00–10:30, 10:45–12:00
    assert result.unscheduled[0].reason == "Needs about 4 h, but only 2 h 45 min fit before the deadline."


def test_a_passed_deadline_or_one_before_any_free_time_is_unscheduled() -> None:
    late = task("Late", due=BEFORE - timedelta(hours=1))
    early = task("Early", due=local(MONDAY, 8))
    result = plan([late, early])

    assert result.sessions == []
    reasons = {u.title: u.reason for u in result.unscheduled}
    assert reasons == {
        "Late": "The deadline has already passed.",
        "Early": "Needs about 2 h, but no free time was left before the deadline.",
    }


def test_free_time_too_short_for_a_session_is_named_as_such() -> None:
    # 45 minutes can't be split into pieces of at least 30, so 30-minute free
    # times can't take them: free time is there, it's just too short.
    quiz = task("Quiz", minutes=45)
    slots = [FreeSlot(day, time(18), time(18, 30)) for day in range(7)]
    result = plan([quiz], free_slots=slots)

    assert result.sessions == []
    assert result.unscheduled[0].reason == (
        "Needs about 45 min, but the free time left in this period was too short for it."
    )


def test_free_time_after_the_deadline_doesnt_count() -> None:
    # 15 minutes before the deadline (too short), long free time only after it.
    report = task("Report", due=local(MONDAY, 12), minutes=60)
    slots = [FreeSlot(0, time(11, 45), time(12)), FreeSlot(0, time(14), time(18))]
    result = plan([report], free_slots=slots)

    assert result.sessions == []
    assert result.unscheduled[0].reason == (
        "Needs about 1 h, but the free time left before the deadline was too short for it."
    )


def test_a_daily_limit_that_leaves_no_room_is_named_as_such() -> None:
    quiz = task("Quiz", minutes=45)
    result = plan([quiz], daily_limit=30)

    assert result.sessions == []
    assert result.unscheduled[0].reason == (
        "Needs about 45 min, but the daily study limit left no room for it in this period."
    )


def test_free_time_used_up_by_other_tasks_is_no_free_time_left() -> None:
    first = task("First", due=local(MONDAY, 12), priority=TaskPriority.HIGH, minutes=90)
    second = task("Second", due=local(MONDAY, 12), minutes=60)
    result = plan([first, second], free_slots=[FreeSlot(0, time(10), time(11, 30))])

    reasons = {u.title: u.reason for u in result.unscheduled}
    assert reasons == {"Second": "Needs about 1 h, but no free time was left before the deadline."}


def test_nothing_is_planned_in_the_past_and_starts_are_rounded_up() -> None:
    now = local(MONDAY, 14, 7)
    essay = task(minutes=60)
    result = plan([essay], now=now)

    assert result.sessions[0].start_at == local(MONDAY, 14, 15)


def test_earliest_deadline_first_then_priority() -> None:
    later = task("Later", due=local(MONDAY + timedelta(days=5), 12), priority=TaskPriority.HIGH, minutes=60)
    sooner = task("Sooner", due=local(MONDAY + timedelta(days=1), 12), priority=TaskPriority.LOW, minutes=60)
    no_deadline = task("Someday", priority=TaskPriority.HIGH, minutes=60)
    high = task("High", due=local(MONDAY + timedelta(days=1), 12), priority=TaskPriority.HIGH, minutes=60)

    result = plan([no_deadline, later, sooner, high])

    assert [s.title for s in result.sessions] == ["High", "Sooner", "Later", "Someday"]


def test_the_needed_time_comes_from_the_ai_then_the_estimate_then_the_priority() -> None:
    assert needed_minutes(task(priority=TaskPriority.HIGH)) == 180
    assert needed_minutes(task(priority=TaskPriority.MEDIUM)) == 120
    assert needed_minutes(task(priority=TaskPriority.LOW)) == 60
    assert needed_minutes(task(minutes=50)) == 60  # rounded up to 15 minutes
    # The student's own estimate wins over the AI's ("the student decides").
    assert needed_minutes(task(minutes=50), advised=100) == 60
    assert needed_minutes(task(), advised=100) == 105


def test_the_ai_order_minutes_and_rationale_are_used_when_they_fit() -> None:
    first = task("First by deadline", due=local(MONDAY + timedelta(days=3), 12), minutes=60)
    second = task("AI's pick", due=local(MONDAY + timedelta(days=4), 12))  # no estimate of its own
    advice = PlanAdvice(
        tasks=[TaskAdvice(second.id, 30, "Quick win first."), TaskAdvice(first.id, None, None)],
        summary="Starts with the quick one.",
    )

    result = plan([first, second], advice=advice)

    assert result.followed_ai_order
    assert [s.title for s in result.sessions] == ["AI's pick", "First by deadline"]
    assert minutes_for(result, second) == 30
    assert result.sessions[0].rationale == "Quick win first."
    # Without an AI rationale, the session says when the task is due.
    assert result.sessions[1].rationale == "Due Thu, Dec 3, 12:00."


def test_an_ai_order_that_leaves_more_unplanned_is_not_used() -> None:
    # Only Monday 09:00–10:00 is free. The AI puts the no-deadline task first,
    # which would leave the task due Monday 10:00 without any time.
    slots = [FreeSlot(0, time(9), time(10))]
    due_soon = task("Due soon", due=local(MONDAY, 10), minutes=60)
    someday = task("Someday", minutes=60)
    advice = PlanAdvice(tasks=[TaskAdvice(someday.id, None, None)], summary=None)

    result = plan([due_soon, someday], free_slots=slots, advice=advice)

    assert not result.followed_ai_order
    assert [s.title for s in result.sessions] == ["Due soon"]
    assert [u.title for u in result.unscheduled] == ["Someday"]


def test_an_ai_order_that_misses_more_time_is_not_used() -> None:
    slots = [FreeSlot(0, time(9), time(10)), FreeSlot(0, time(11), time(12))]
    due_soon = task("Due soon", due=local(MONDAY, 10), minutes=60)
    someday = task("Someday", minutes=60)
    advice = PlanAdvice(tasks=[TaskAdvice(someday.id, None, None)], summary=None)

    result = plan([due_soon, someday], free_slots=slots, advice=advice)

    assert not result.followed_ai_order
    assert [s.title for s in result.sessions] == ["Due soon", "Someday"]
    assert result.unscheduled == []


def test_free_times_are_local_across_a_daylight_saving_change() -> None:
    # Berlin moves from UTC+1 to UTC+2 on Sunday 2027-03-28.
    slots = [FreeSlot(4, time(9), time(10)), FreeSlot(0, time(9), time(10))]
    friday = date(2027, 3, 26)
    essay = task(minutes=120)
    result = schedule(
        [essay], start_date=friday, end_date=friday + timedelta(days=3), zone=BERLIN,
        now=datetime(2027, 3, 25, tzinfo=timezone.utc), free_slots=slots, daily_limit=None,
    )

    starts = [s.start_at for s in result.sessions]
    assert starts == [
        datetime(2027, 3, 26, 8, 0, tzinfo=timezone.utc),  # 09:00 CET
        datetime(2027, 3, 29, 7, 0, tzinfo=timezone.utc),  # 09:00 CEST
    ]


def test_a_date_only_deadline_is_described_without_a_time() -> None:
    essay = task(due=local(MONDAY + timedelta(days=1), 23, 59), date_only=True, minutes=60)
    result = plan([essay])
    assert result.sessions[0].rationale == "Due Tue, Dec 1."
    assert plan([task(minutes=60)]).sessions[0].rationale == "No deadline."


def test_many_tasks_never_overlap() -> None:
    tasks = [
        task(f"Task {i}", due=local(MONDAY + timedelta(days=i % 7), 20), minutes=45 + 30 * i,
             priority=list(TaskPriority)[i % 3])
        for i in range(12)
    ]
    result = plan(tasks, daily_limit=240, free_slots=[FreeSlot(d, time(8), time(12)) for d in range(7)]
                  + [FreeSlot(d, time(13), time(18)) for d in range(7)])

    assert_rules(result, tasks)
    assert all(isinstance(s, PlannedSession) for s in result.sessions)
    for t in tasks:
        fully = minutes_for(result, t) >= needed_minutes(t)
        assert fully or any(u.task_id == t.id for u in result.unscheduled), t.title


def test_format_minutes() -> None:
    assert [format_minutes(m) for m in (45, 60, 90, 600)] == ["45 min", "1 h", "1 h 30 min", "10 h"]


def test_a_deadline_before_the_period_says_so() -> None:
    due = local(MONDAY, 12)
    result = plan([task(due=due)], start_date=MONDAY + timedelta(days=2))
    assert result.unscheduled[0].reason == "The deadline is before this plan starts."


def test_a_period_at_the_end_of_the_calendar_doesnt_crash() -> None:
    result = schedule(
        [task(minutes=60)], start_date=date(9999, 12, 25), end_date=date(9999, 12, 31),
        zone=ZoneInfo("America/New_York"), now=BEFORE, free_slots=[], daily_limit=None,
    )
    assert len(result.sessions) == 1 and result.unscheduled == []


def lengths(result: Schedule, planned: PlanTask) -> list[int]:
    return [
        int((s.end_at - s.start_at).total_seconds() // 60) for s in result.sessions if s.task_id == planned.id
    ]


def test_a_task_is_split_without_a_15_minute_leftover() -> None:
    essay = task(minutes=105)
    result = plan([essay], days=1)
    assert_rules(result, [essay])
    assert lengths(result, essay) == [75, 30]  # not 90 + 15


def test_the_end_of_a_free_time_gets_no_15_minute_piece() -> None:
    # Monday 09:00–10:30: the quiz takes 09:00–10:00; 10:15–10:30 is too short for the essay,
    # which starts on Tuesday instead.
    quiz = task("Quiz", minutes=60, due=local(MONDAY, 20), priority=TaskPriority.HIGH)
    essay = task("Essay", minutes=120)
    slots = [FreeSlot(0, time(9), time(10, 30)), FreeSlot(1, time(9), time(12))]
    result = plan([quiz, essay], free_slots=slots)
    assert_rules(result, [quiz, essay])
    essay_starts = [s.start_at for s in result.sessions if s.task_id == essay.id]
    assert min(essay_starts) == local(MONDAY + timedelta(days=1), 9)
    assert minutes_for(result, essay) == 120 and result.unscheduled == []


def test_no_piece_that_would_leave_a_15_minute_rest() -> None:
    # 40 free minutes on Monday for a 45-minute task: 30 now would leave 15, so it waits for Tuesday.
    reading = task("Reading", minutes=45)
    slots = [FreeSlot(0, time(9), time(9, 40)), FreeSlot(1, time(9), time(10))]
    result = plan([reading], free_slots=slots)
    assert lengths(result, reading) == [45]
    assert result.sessions[0].start_at == local(MONDAY + timedelta(days=1), 9)


def test_a_task_that_needs_15_minutes_still_gets_them() -> None:
    quick = task("Quick check", minutes=15)
    result = plan([quick], days=1)
    assert lengths(result, quick) == [15]


def test_a_small_daily_limit_splits_without_short_pieces() -> None:
    essay = task(minutes=120)
    result = plan([essay], daily_limit=45)
    assert_rules(result, [essay])
    assert lengths(result, essay) == [45, 45, 30]


def test_free_times_that_touch_still_get_a_break_between_sessions() -> None:
    # The API allows touching free times (09:00–10:30, 10:30–12:00, 12:00–13:30).
    slots = [FreeSlot(0, time(9), time(10, 30)), FreeSlot(0, time(10, 30), time(12)), FreeSlot(0, time(12), time(13, 30))]
    essay = task(minutes=360)
    result = plan([essay], days=1, free_slots=slots)

    assert_rules(result, [essay])
    assert [(s.start_at, s.end_at) for s in result.sessions] == [
        (local(MONDAY, 9), local(MONDAY, 10, 30)),
        (local(MONDAY, 10, 45), local(MONDAY, 12)),
        (local(MONDAY, 12, 15), local(MONDAY, 13, 30)),
    ]


def test_free_times_closer_than_a_break_wait_for_it() -> None:
    slots = [FreeSlot(0, time(9), time(10)), FreeSlot(0, time(10, 5), time(11, 30))]
    essay = task(minutes=135)
    result = plan([essay], days=1, free_slots=slots)

    assert_rules(result, [essay])
    assert [(s.start_at, s.end_at) for s in result.sessions] == [
        (local(MONDAY, 9), local(MONDAY, 10)),
        (local(MONDAY, 10, 15), local(MONDAY, 11, 30)),
    ]


def test_random_plans_keep_every_rule() -> None:
    """Seeded random free times, tasks, limits and advice, in several zones."""
    import random

    rng = random.Random(20261126)
    zones = [ISTANBUL, BERLIN, ZoneInfo("America/New_York"), ZoneInfo("Pacific/Auckland"), ZoneInfo("Asia/Kolkata")]
    for _ in range(1500):
        zone = rng.choice(zones)
        now = BEFORE + timedelta(minutes=rng.randint(0, 3 * 24 * 60))
        start = now.astimezone(zone).date() + timedelta(days=rng.randint(0, 2))
        slots = []
        for weekday in range(7):
            at = rng.randint(6, 20) * 60
            for _ in range(rng.randint(0, 3)):
                begin = at + rng.choice([0, 5, 15, 30])
                end = begin + rng.choice([15, 20, 40, 60, 95, 180])
                if end >= 24 * 60:
                    break
                slots.append(FreeSlot(weekday, time(begin // 60, begin % 60), time(end // 60, end % 60)))
                at = end
        tasks = [
            task(
                f"T{i}",
                due=None if rng.random() < 0.2 else now + timedelta(minutes=rng.randint(-600, 20 * 24 * 60)),
                minutes=rng.choice([None, 15, 30, 45, 100, 105, 180, 600]),
                priority=rng.choice(list(TaskPriority)),
            )
            for i in range(rng.randint(1, 6))
        ]
        limit = rng.choice([None, 30, 45, 120])
        advice = None
        if rng.random() < 0.5:
            shuffled = rng.sample(tasks, len(tasks))
            advice = PlanAdvice([TaskAdvice(t.id, rng.choice([None, 40, 200]), None) for t in shuffled], None)
        result = plan(
            tasks, days=rng.randint(1, 14), start_date=start, zone=zone, now=now,
            free_slots=slots if rng.random() < 0.8 else [], daily_limit=limit, advice=advice,
        )
        assert_rules(result, tasks)
        assert all(s.start_at >= now for s in result.sessions)
        if limit is not None:
            per_day: dict[date, int] = {}
            for s in result.sessions:
                day = s.start_at.astimezone(zone).date()
                per_day[day] = per_day.get(day, 0) + int((s.end_at - s.start_at).total_seconds() // 60)
            assert max(per_day.values(), default=0) <= limit
