"""Free times (contract "Free times", v0.5): `GET`/`PUT availability`.

Weekly slots in the student's local wall-clock time, with weekday names. The
API stores them as sent; the planner converts them with the request's zone.
"""

import enum
import re
from typing import Annotated, Any, Self

from pydantic import BaseModel, BeforeValidator, Field, model_validator

SLOTS_PER_DAY_MAX = 6
SLOT_MIN_MINUTES = 15

_TIME = re.compile(r"([01]\d|2[0-3]):[0-5]\d")


class Weekday(enum.StrEnum):
    MONDAY = "monday"
    TUESDAY = "tuesday"
    WEDNESDAY = "wednesday"
    THURSDAY = "thursday"
    FRIDAY = "friday"
    SATURDAY = "saturday"
    SUNDAY = "sunday"

    @property
    def number(self) -> int:
        """0 = Monday … 6 = Sunday, like `date.weekday()` and the database."""
        return list(Weekday).index(self)

    @classmethod
    def from_index(cls, index: int) -> "Weekday":
        return list(Weekday)[index]


def _clock_time(value: Any) -> Any:
    if not isinstance(value, str) or not _TIME.fullmatch(value):
        raise ValueError("Use a time in the form HH:MM, e.g. 09:00.")
    return value


ClockTime = Annotated[str, BeforeValidator(_clock_time)]


def minutes_of(clock_time: str) -> int:
    hours, minutes = clock_time.split(":")
    return int(hours) * 60 + int(minutes)


_DAY_NAMES = {day: day.value.capitalize() for day in Weekday}


class AvailabilitySlot(BaseModel):
    day: Weekday
    start_time: ClockTime
    end_time: ClockTime

    @model_validator(mode="after")
    def _start_before_end(self) -> Self:
        length = minutes_of(self.end_time) - minutes_of(self.start_time)
        if length <= 0:
            raise ValueError(
                f"{_DAY_NAMES[self.day]} {self.start_time}–{self.end_time}: the end must be after"
                " the start on the same day."
            )
        if length < SLOT_MIN_MINUTES:
            raise ValueError(
                f"{_DAY_NAMES[self.day]} {self.start_time}–{self.end_time}: a free time must last"
                f" at least {SLOT_MIN_MINUTES} minutes."
            )
        return self

    def sort_key(self) -> tuple[int, str]:
        return self.day.number, self.start_time


class Availability(BaseModel):
    """Body and response of `GET`/`PUT availability`. `PUT` replaces every slot."""

    slots: list[AvailabilitySlot] = Field(default_factory=list, max_length=SLOTS_PER_DAY_MAX * 7)

    @model_validator(mode="after")
    def _per_day_rules(self) -> Self:
        by_day: dict[Weekday, list[AvailabilitySlot]] = {}
        for slot in self.slots:
            by_day.setdefault(slot.day, []).append(slot)
        for day, slots in by_day.items():
            if len(slots) > SLOTS_PER_DAY_MAX:
                raise ValueError(f"{_DAY_NAMES[day]} can have at most {SLOTS_PER_DAY_MAX} free times.")
            slots.sort(key=AvailabilitySlot.sort_key)
            for earlier, later in zip(slots, slots[1:]):
                # Touching is fine (09:00–12:00 and 12:00–13:00), overlapping isn't.
                if minutes_of(later.start_time) < minutes_of(earlier.end_time):
                    raise ValueError(
                        f"{_DAY_NAMES[day]}: {earlier.start_time}–{earlier.end_time} and"
                        f" {later.start_time}–{later.end_time} overlap."
                    )
        self.slots.sort(key=AvailabilitySlot.sort_key)
        return self
