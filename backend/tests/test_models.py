from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, StatementError
from sqlalchemy.orm import Session

from app.models import (
    Availability,
    Document,
    DocumentStatus,
    Job,
    ProposedTask,
    Student,
    StudyPlan,
    StudyPlanStatus,
    StudySession,
    Task,
    TaskCategory,
    TaskPriority,
    TaskStatus,
)


def make_student(db: Session, email: str = "ada@uni.edu") -> Student:
    student = Student(email=email, full_name="Ada Lovelace", hashed_password="not-a-real-hash")
    db.add(student)
    db.commit()
    return student


def test_task_defaults(db: Session) -> None:
    student = make_student(db)
    task = Task(student_id=student.id, title="Essay")
    db.add(task)
    db.commit()

    loaded = db.scalars(select(Task)).one()
    assert loaded.status is TaskStatus.TODO
    assert loaded.priority is TaskPriority.MEDIUM
    assert loaded.category is TaskCategory.OTHER
    assert loaded.due_at is None and loaded.due_date_only is False and loaded.due_date is None
    assert loaded.created_at.tzinfo == timezone.utc


def test_timestamps_come_back_as_aware_utc(db: Session) -> None:
    student = make_student(db)
    istanbul = timezone(timedelta(hours=3))
    db.add(Task(student_id=student.id, title="Lab", due_at=datetime(2026, 11, 20, 17, 0, tzinfo=istanbul)))
    db.commit()
    db.expire_all()

    loaded = db.scalars(select(Task)).one()
    assert loaded.due_at == datetime(2026, 11, 20, 14, 0, tzinfo=timezone.utc)
    assert loaded.due_at.tzinfo == timezone.utc


def test_naive_timestamps_are_refused(db: Session) -> None:
    student = make_student(db)
    db.add(Task(student_id=student.id, title="Lab", due_at=datetime(2026, 11, 20, 17, 0)))

    with pytest.raises(StatementError):
        db.commit()


def test_enums_are_stored_as_the_contract_values(db: Session) -> None:
    student = make_student(db)
    db.add(Task(student_id=student.id, title="Exam", status=TaskStatus.IN_PROGRESS, category=TaskCategory.EXAM))
    db.commit()

    row = db.connection().exec_driver_sql("SELECT status, category, priority FROM tasks").one()
    assert tuple(row) == ("in_progress", "exam", "medium")


@pytest.mark.parametrize(
    "deadline",
    [
        {"due_date_only": True},  # no date
        {"due_date_only": True, "due_date": date(2026, 12, 1)},  # no due_at
        {"due_date": date(2026, 12, 1), "due_at": datetime(2026, 12, 1, 20, 59, tzinfo=timezone.utc)},
    ],
)
def test_the_database_refuses_impossible_deadlines(db: Session, deadline: dict[str, object]) -> None:
    student = make_student(db)
    db.add(Task(student_id=student.id, title="Essay", **deadline))

    with pytest.raises(IntegrityError):
        db.commit()


def test_a_date_only_deadline_is_stored(db: Session) -> None:
    student = make_student(db)
    db.add(Task(student_id=student.id, title="Essay", due_date_only=True, due_date=date(2026, 12, 1),
                due_at=datetime(2026, 12, 1, 20, 59, tzinfo=timezone.utc)))
    db.commit()

    assert db.scalars(select(Task)).one().due_date == date(2026, 12, 1)


def test_emails_are_unique_and_lower_case(db: Session) -> None:
    make_student(db, "ada@uni.edu")

    db.add(Student(email="ada@uni.edu", full_name="Other", hashed_password="h"))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()

    db.add(Student(email="Bob@uni.edu", full_name="Bob", hashed_password="h"))
    with pytest.raises(IntegrityError):
        db.commit()


def test_deleting_a_student_deletes_their_data(db: Session) -> None:
    ada = make_student(db, "ada@uni.edu")
    bob = make_student(db, "bob@uni.edu")
    expires = datetime(2026, 11, 26, tzinfo=timezone.utc)
    db.add_all([
        Task(student_id=ada.id, title="Ada's task"),
        Task(student_id=bob.id, title="Bob's task"),
        ProposedTask(student_id=ada.id, title="Ada's proposal", expires_at=expires),
    ])
    db.commit()

    db.delete(ada)
    db.commit()

    assert db.scalars(select(Task.title)).all() == ["Bob's task"]
    assert db.scalars(select(ProposedTask)).all() == []


def test_a_task_needs_an_existing_student(db: Session) -> None:
    import uuid

    db.add(Task(student_id=uuid.uuid4(), title="Orphan"))
    with pytest.raises(IntegrityError):
        db.commit()


def test_deleting_a_confirmed_task_keeps_the_proposal_record(db: Session) -> None:
    student = make_student(db)
    task = Task(student_id=student.id, title="Essay")
    db.add(task)
    db.commit()
    proposal = ProposedTask(
        student_id=student.id, title="Essay", expires_at=datetime(2026, 11, 26, tzinfo=timezone.utc),
        confirmed_at=datetime(2026, 11, 25, tzinfo=timezone.utc), confirmed_task_id=task.id,
    )
    db.add(proposal)
    db.commit()

    db.delete(task)
    db.commit()
    db.expire_all()

    loaded = db.scalars(select(ProposedTask)).one()
    assert loaded.confirmed_task_id is None
    assert loaded.confirmed_at is not None  # still can't be confirmed again


EXPIRES = datetime(2026, 11, 26, tzinfo=timezone.utc)


def test_is_confirmed_works_in_python_and_in_queries(db: Session) -> None:
    student = make_student(db)
    open_one = ProposedTask(student_id=student.id, title="Open", expires_at=EXPIRES)
    done_one = ProposedTask(student_id=student.id, title="Done", expires_at=EXPIRES)
    db.add_all([open_one, done_one])
    db.commit()

    done_one.is_confirmed = True  # the backend's existing code sets it like this
    db.commit()

    assert done_one.confirmed_at is not None and done_one.is_confirmed
    assert not open_one.is_confirmed
    assert db.scalars(select(ProposedTask.title).where(~ProposedTask.is_confirmed)).all() == ["Open"]
    assert db.scalars(select(ProposedTask.title).where(ProposedTask.is_confirmed)).all() == ["Done"]

    first = done_one.confirmed_at
    done_one.is_confirmed = True  # confirming again keeps the first time
    assert done_one.confirmed_at == first


def test_estimated_minutes_is_optional_and_in_range(db: Session) -> None:
    # Contract v0.5: null (the planner estimates from the priority) or 15–1440.
    student = make_student(db)
    db.add_all([
        Task(student_id=student.id, title="Essay"),
        Task(student_id=student.id, title="Lab", estimated_minutes=15),
    ])
    db.commit()
    assert sorted(db.scalars(select(Task.estimated_minutes)).all(), key=str) == [15, None]

    for minutes in (14, 1441):
        db.add(Task(student_id=student.id, title="Out of range", estimated_minutes=minutes))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()


def test_an_availability_slot(db: Session) -> None:
    student = make_student(db)
    db.add(Availability(student_id=student.id, day_of_week=0, start_time="09:00", end_time="11:30"))
    db.commit()

    assert db.scalars(select(Availability)).one().end_time == "11:30"


@pytest.mark.parametrize(
    ("day", "start", "end"),
    [(7, "09:00", "10:00"), (-1, "09:00", "10:00"), (0, "10:00", "09:00"), (0, "9:00", "10:00")],
)
def test_impossible_availability_slots_are_refused(db: Session, day: int, start: str, end: str) -> None:
    student = make_student(db)
    db.add(Availability(student_id=student.id, day_of_week=day, start_time=start, end_time=end))

    with pytest.raises(IntegrityError):
        db.commit()


def test_a_document_uses_the_contract_status_values(db: Session) -> None:
    student = make_student(db)
    db.add(Document(student_id=student.id, filename="os-lecture-7.pdf", content_type="application/pdf",
                    file_path="uploads/x.pdf", file_size_bytes=1024, page_count=42))
    db.commit()

    loaded = db.scalars(select(Document)).one()
    assert loaded.status is DocumentStatus.PROCESSING
    assert loaded.uploaded_at.tzinfo == timezone.utc
    row = db.connection().exec_driver_sql("SELECT status FROM documents").one()
    assert tuple(row) == ("processing",)
    assert [s.value for s in DocumentStatus] == ["processing", "ready", "failed"]


def test_deleting_a_student_deletes_every_table_s_rows(db: Session) -> None:
    student = make_student(db)
    db.add_all([
        Task(student_id=student.id, title="Task"),
        ProposedTask(student_id=student.id, title="Proposal", expires_at=EXPIRES),
        Availability(student_id=student.id, day_of_week=2, start_time="18:00", end_time="20:00"),
        Document(student_id=student.id, filename="a.png", content_type="image/png",
                 file_path="uploads/a.png", file_size_bytes=10),
        Job(student_id=student.id, type="study_plan_generation"),
        _plan(student, sessions=1),
    ])
    db.commit()

    db.delete(student)
    db.commit()

    for model in (Task, ProposedTask, Availability, Document, Job, StudyPlan, StudySession):
        assert db.scalars(select(model)).all() == []


# --- study plans (contract v0.5) -----------------------------------------------

START = datetime(2026, 11, 30, 9, 0, tzinfo=timezone.utc)


def _plan(student: Student, *, sessions: int = 0, status: StudyPlanStatus = StudyPlanStatus.PROPOSED) -> StudyPlan:
    plan = StudyPlan(
        student_id=student.id, status=status, start_date=date(2026, 11, 30), end_date=date(2026, 12, 6),
        timezone="Europe/Istanbul", expires_at=EXPIRES,
    )
    plan.sessions = [
        StudySession(title=f"Session {i}", start_at=START + timedelta(hours=2 * i),
                     end_at=START + timedelta(hours=2 * i, minutes=90))
        for i in range(sessions)
    ]
    return plan


def test_a_student_has_at_most_one_confirmed_plan(db: Session) -> None:
    student = make_student(db)
    db.add_all([_plan(student, status=StudyPlanStatus.CONFIRMED), _plan(student), _plan(student)])
    db.commit()  # any number of proposed plans

    db.add(_plan(student, status=StudyPlanStatus.CONFIRMED))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()

    other = make_student(db, "bob@uni.edu")
    db.add(_plan(other, status=StudyPlanStatus.CONFIRMED))
    db.commit()


def test_deleting_a_plan_deletes_its_sessions_but_a_deleted_task_keeps_them(db: Session) -> None:
    student = make_student(db)
    task = Task(student_id=student.id, title="Essay")
    db.add(task)
    db.commit()
    plan = _plan(student, sessions=2)
    plan.sessions[0].task_id = task.id
    db.add(plan)
    db.commit()

    db.delete(task)  # the contract lets a session point to a deleted task
    db.commit()
    assert len(db.scalars(select(StudySession)).all()) == 2

    db.delete(plan)
    db.commit()
    assert db.scalars(select(StudySession)).all() == []


def test_a_session_must_end_after_it_starts(db: Session) -> None:
    student = make_student(db)
    plan = _plan(student)
    plan.sessions = [StudySession(title="Backwards", start_at=START, end_at=START)]
    db.add(plan)
    with pytest.raises(IntegrityError):
        db.commit()
