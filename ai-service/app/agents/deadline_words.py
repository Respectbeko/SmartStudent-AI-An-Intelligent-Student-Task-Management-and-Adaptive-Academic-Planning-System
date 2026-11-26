"""Turn the words a student used for a deadline into a date and a time.

The model only copies the words ("next Friday", "December 5", "2pm") from
the message; this module does the date arithmetic, which qwen2.5:3b gets
wrong most of the time. Anything it can't read returns None, so the caller
leaves the deadline empty and warns instead of guessing.

Rules (the student reviews every proposal before it is saved):
- "today", "tonight"; "tomorrow"; "the day after tomorrow".
- A weekday, also with "this", "on", "by", "until", "before": the coming
  one (today's own weekday means today). "next Friday" is the Friday of
  next week (weeks start on Monday), as the chat's calendar says too.
- "in N days" / "in N weeks" (digits or one to ten), also without "in".
- A date: "December 5", "Dec 5th", "5 December", "5th of Dec", with an
  optional year, or ISO "2026-12-05". Without a year: its next occurrence
  from today.
- A time: "14:00", "9:30", "2pm", "2:30 pm", "noon".
"""

import re
from datetime import date, time, timedelta

WEEKDAYS = {
    name: index
    for index, names in enumerate(
        (
            ("monday", "mon"),
            ("tuesday", "tue", "tues"),
            ("wednesday", "wed"),
            ("thursday", "thu", "thur", "thurs"),
            ("friday", "fri"),
            ("saturday", "sat"),
            ("sunday", "sun"),
        )
    )
    for name in names
}

MONTHS = {
    name: index + 1
    for index, names in enumerate(
        (
            ("january", "jan"),
            ("february", "feb"),
            ("march", "mar"),
            ("april", "apr"),
            ("may",),
            ("june", "jun"),
            ("july", "jul"),
            ("august", "aug"),
            ("september", "sep", "sept"),
            ("october", "oct"),
            ("november", "nov"),
            ("december", "dec"),
        )
    )
    for name in names
}

NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "a": 1, "an": 1,
}

_FILLER = re.compile(
    r"\b(?:due|by|on|until|till|before|the|of|at|is|it's|its|this coming)\b"
)
_WEEKDAY = re.compile(r"^(this|next|coming)?\s*([a-z]+)$")
# "in 3 days", also "within 3 days" and just "3 days" (the model often drops "in").
_IN_N = re.compile(r"^(?:in\s+|within\s+)?(\d+|[a-z]+)\s+(day|days|week|weeks)$")
_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
_MONTH_DAY = re.compile(r"^([a-z]+)\.?\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(\d{4}))?$")
_DAY_MONTH = re.compile(r"^(\d{1,2})(?:st|nd|rd|th)?\s+([a-z]+)\.?(?:,?\s+(\d{4}))?$")
_CLOCK = re.compile(r"^(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)?$")


def _clean(text: str) -> str:
    text = text.casefold().replace(",", " ")
    text = _FILLER.sub(" ", text)
    return " ".join(text.split())


def _make_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _next_occurrence(today: date, month: int, day: int, year: int | None) -> date | None:
    if year is not None:
        return _make_date(year, month, day)
    candidate = _make_date(today.year, month, day)
    if candidate is not None and candidate >= today:
        return candidate
    return _make_date(today.year + 1, month, day)


def resolve_date(text: str | None, today: date) -> date | None:
    """The date the words mean, counted from `today` (the student's local
    date), or None if they can't be read."""

    if not text:
        return None
    words = _clean(text)

    if words in ("today", "tonight", "this evening", "this afternoon", "this morning"):
        return today
    if words in ("tomorrow", "tmrw", "tomorrow morning", "tomorrow evening", "tomorrow night"):
        return today + timedelta(days=1)
    if words in ("day after tomorrow", "overmorrow"):
        return today + timedelta(days=2)

    if match := _WEEKDAY.match(words):
        modifier, name = match.groups()
        if name in WEEKDAYS:
            if modifier == "next":
                next_monday = today + timedelta(days=7 - today.weekday())
                return next_monday + timedelta(days=WEEKDAYS[name])
            ahead = (WEEKDAYS[name] - today.weekday()) % 7
            return today + timedelta(days=ahead)

    if match := _IN_N.match(words):
        amount, unit = match.groups()
        count = int(amount) if amount.isdigit() else NUMBER_WORDS.get(amount)
        if count is not None and count <= 366:
            days = count * 7 if unit.startswith("week") else count
            return today + timedelta(days=days)

    if match := _ISO.match(words):
        return _make_date(*(int(part) for part in match.groups()))

    if match := _MONTH_DAY.match(words):
        month_name, day, year = match.groups()
        if month_name in MONTHS:
            return _next_occurrence(
                today, MONTHS[month_name], int(day), int(year) if year else None
            )

    if match := _DAY_MONTH.match(words):
        day, month_name, year = match.groups()
        if month_name in MONTHS:
            return _next_occurrence(
                today, MONTHS[month_name], int(day), int(year) if year else None
            )

    return None


def resolve_time(text: str | None) -> time | None:
    """The wall-clock time the words mean ("2pm" -> 14:00), or None."""

    if not text:
        return None
    words = " ".join(text.casefold().replace("at ", " ").split())

    if words in ("noon", "midday", "12 noon"):
        return time(12, 0)

    match = _CLOCK.match(words)
    if match is None:
        return None
    hour, minute, meridiem = match.groups()
    hour, minute = int(hour), int(minute or 0)
    if minute > 59:
        return None

    if meridiem:
        if not 1 <= hour <= 12:
            return None
        if meridiem.startswith("p") and hour != 12:
            hour += 12
        elif meridiem.startswith("a") and hour == 12:
            hour = 0
    elif minute == 0 and ":" not in words:
        # A bare number ("at 5") could be morning or evening: not guessed.
        return None

    if hour > 23:
        return None
    return time(hour, minute)


_TRAILING_TIME = re.compile(
    r"(?:\s+|^)(?:at\s+)?(\d{1,2}:\d{2}(?:\s*(?:am|pm))?|\d{1,2}\s*(?:am|pm)|noon|midday)$"
)


def split_date_and_time(text: str | None) -> tuple[str | None, str | None]:
    """'Friday 14:00' -> ('Friday', '14:00'). Only a clear time (with ':',
    am/pm or 'noon') is split off, so 'December 5' stays whole."""

    if not text:
        return None, None
    stripped = " ".join(text.split())
    match = _TRAILING_TIME.search(stripped.casefold())
    if match is None:
        return stripped, None
    date_part = stripped[: match.start()].strip(" ,") or None
    return date_part, stripped[match.start(1): match.end(1)]


_TIME_RIGHT_AFTER = re.compile(
    r"^[\s,]*(?:at|by|before|until)?\s*"
    r"(\d{1,2}:\d{2}(?:\s*(?:am|pm))?|\d{1,2}\s*(?:am|pm)|noon|midday)\b"
)


def time_after(day_words: str, message: str) -> str | None:
    """A clear time written right after the deadline's day in the message
    ("tomorrow at noon", "Friday 14:00"), for when the model didn't copy it."""

    text = " ".join(message.casefold().split())
    day = " ".join(day_words.casefold().split())
    index = text.find(day)
    if index < 0:
        return None
    match = _TIME_RIGHT_AFTER.match(text[index + len(day):])
    return match.group(1) if match else None


def appears_in(words: str | None, message: str) -> bool:
    """Whether the copied words really are in the student's message, so a
    deadline the model made up is never used."""

    if not words or not words.strip():
        return False
    needle = " ".join(words.casefold().split())
    haystack = " ".join(message.casefold().split())
    return needle in haystack
