"""Free times (contract "Free times", v0.5): the weekly slots the planner fills.

Local wall-clock times with weekday names, stored as sent. `PUT` replaces
every slot; the rules (format, 15 minutes or more, at most 6 per day, no
overlaps) are checked in `app.schemas.availability`.
"""

from fastapi import APIRouter
from sqlalchemy import delete, select

from app.database import DbSession
from app.models import Availability as AvailabilityRow
from app.models import Student
from app.schemas import Availability, AvailabilitySlot, Weekday
from app.security import CurrentStudent

router = APIRouter(prefix="/availability", tags=["Free times"])


def load_slots(db: DbSession, student: Student) -> list[AvailabilitySlot]:
    rows = db.scalars(
        select(AvailabilityRow)
        .where(AvailabilityRow.student_id == student.id)
        .order_by(AvailabilityRow.day_of_week, AvailabilityRow.start_time)
    )
    return [
        AvailabilitySlot(day=Weekday.from_index(row.day_of_week), start_time=row.start_time, end_time=row.end_time)
        for row in rows
    ]


@router.get("", response_model=Availability)
def get_availability(student: CurrentStudent, db: DbSession) -> Availability:
    """Monday first, then by start time; `{"slots": []}` when none are set."""
    return Availability(slots=load_slots(db, student))


@router.put("", response_model=Availability)
def put_availability(payload: Availability, student: CurrentStudent, db: DbSession) -> Availability:
    db.execute(delete(AvailabilityRow).where(AvailabilityRow.student_id == student.id))
    for slot in payload.slots:
        db.add(
            AvailabilityRow(
                student_id=student.id,
                day_of_week=slot.day.number,
                start_time=slot.start_time,
                end_time=slot.end_time,
            )
        )
    db.commit()
    return Availability(slots=load_slots(db, student))
