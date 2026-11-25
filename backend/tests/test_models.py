from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, StatementError
from sqlalchemy.orm import Session

from app.models import ProposedTask, Task, TaskCategory, TaskPriority, TaskStatus, User


def make_user(db: Session, email: str = "ada@uni.edu") -> User:
    user = User(email=email, full_name="Ada Lovelace", hashed_password="not-a-real-hash")
    db.add(user)
    db.commit()
    return user


def test_task_defaults(db: Session) -> None:
    user = make_user(db)
    task = Task(user_id=user.id, title="Essay")
    db.add(task)
    db.commit()

    loaded = db.scalars(select(Task)).one()
    assert loaded.status is TaskStatus.TODO
    assert loaded.priority is TaskPriority.MEDIUM
    assert loaded.category is TaskCategory.OTHER
    assert loaded.due_at is None and loaded.due_date_only is False and loaded.due_date is None
    assert loaded.created_at.tzinfo == timezone.utc


def test_timestamps_come_back_as_aware_utc(db: Session) -> None:
    user = make_user(db)
    istanbul = timezone(timedelta(hours=3))
    db.add(Task(user_id=user.id, title="Lab", due_at=datetime(2026, 11, 20, 17, 0, tzinfo=istanbul)))
    db.commit()
    db.expire_all()

    loaded = db.scalars(select(Task)).one()
    assert loaded.due_at == datetime(2026, 11, 20, 14, 0, tzinfo=timezone.utc)
    assert loaded.due_at.tzinfo == timezone.utc


def test_naive_timestamps_are_refused(db: Session) -> None:
    user = make_user(db)
    db.add(Task(user_id=user.id, title="Lab", due_at=datetime(2026, 11, 20, 17, 0)))

    with pytest.raises(StatementError):
        db.commit()


def test_enums_are_stored_as_the_contract_values(db: Session) -> None:
    user = make_user(db)
    db.add(Task(user_id=user.id, title="Exam", status=TaskStatus.IN_PROGRESS, category=TaskCategory.EXAM))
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
    user = make_user(db)
    db.add(Task(user_id=user.id, title="Essay", **deadline))

    with pytest.raises(IntegrityError):
        db.commit()


def test_a_date_only_deadline_is_stored(db: Session) -> None:
    user = make_user(db)
    db.add(Task(user_id=user.id, title="Essay", due_date_only=True, due_date=date(2026, 12, 1),
                due_at=datetime(2026, 12, 1, 20, 59, tzinfo=timezone.utc)))
    db.commit()

    assert db.scalars(select(Task)).one().due_date == date(2026, 12, 1)


def test_emails_are_unique_and_lower_case(db: Session) -> None:
    make_user(db, "ada@uni.edu")

    db.add(User(email="ada@uni.edu", full_name="Other", hashed_password="h"))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()

    db.add(User(email="Bob@uni.edu", full_name="Bob", hashed_password="h"))
    with pytest.raises(IntegrityError):
        db.commit()


def test_deleting_a_user_deletes_their_tasks_and_proposals(db: Session) -> None:
    ada = make_user(db, "ada@uni.edu")
    bob = make_user(db, "bob@uni.edu")
    expires = datetime(2026, 11, 26, tzinfo=timezone.utc)
    db.add_all([
        Task(user_id=ada.id, title="Ada's task"),
        Task(user_id=bob.id, title="Bob's task"),
        ProposedTask(user_id=ada.id, title="Ada's proposal", expires_at=expires),
    ])
    db.commit()

    db.delete(ada)
    db.commit()

    assert db.scalars(select(Task.title)).all() == ["Bob's task"]
    assert db.scalars(select(ProposedTask)).all() == []


def test_a_task_needs_an_existing_user(db: Session) -> None:
    import uuid

    db.add(Task(user_id=uuid.uuid4(), title="Orphan"))
    with pytest.raises(IntegrityError):
        db.commit()


def test_deleting_a_confirmed_task_keeps_the_proposal_record(db: Session) -> None:
    user = make_user(db)
    task = Task(user_id=user.id, title="Essay")
    db.add(task)
    db.commit()
    proposal = ProposedTask(
        user_id=user.id, title="Essay", expires_at=datetime(2026, 11, 26, tzinfo=timezone.utc),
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
