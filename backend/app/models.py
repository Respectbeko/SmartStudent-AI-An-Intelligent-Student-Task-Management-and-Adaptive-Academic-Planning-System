"""Database models. Field names and enum values follow docs/api-contract.md (v0.4)."""

import enum
import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    Enum,
    ForeignKey,
    Index,
    String,
    Text,
    Uuid,
    false,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base, UTCDateTime, utc_now


class TaskStatus(enum.StrEnum):
    TODO = "todo"
    IN_PROGRESS = "in_progress"
    DONE = "done"


class TaskPriority(enum.StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class TaskCategory(enum.StrEnum):
    ASSIGNMENT = "assignment"
    EXAM = "exam"
    PROJECT = "project"
    QUIZ = "quiz"
    PRESENTATION = "presentation"
    OTHER = "other"


def _enum_column(enum_class: type[enum.Enum], name: str) -> Enum:
    # Stored as VARCHAR + CHECK (not a PostgreSQL ENUM type), using the
    # lower-case values, so adding a value later is a simple migration.
    return Enum(
        enum_class,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=20,
        values_callable=lambda members: [member.value for member in members],
        validate_strings=True,
    )


# A deadline is one of: date and time, date only, or none (contract "Deadlines").
# For date only, due_date is the source of truth and due_at is 23:59 that day
# in the student's time zone.
_DEADLINE_SHAPE = (
    "(due_date_only AND due_date IS NOT NULL AND due_at IS NOT NULL)"
    " OR (NOT due_date_only AND due_date IS NULL)"
)

# Database limits. The API validates stricter limits in app/schemas.
TITLE_MAX = 255
COURSE_MAX = 100
EMAIL_MAX = 254
FULL_NAME_MAX = 100


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    # Stored lower-cased, so the unique constraint is case-insensitive.
    email: Mapped[str] = mapped_column(String(EMAIL_MAX), unique=True)
    full_name: Mapped[str] = mapped_column(String(FULL_NAME_MAX))
    hashed_password: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now, onupdate=utc_now)

    tasks: Mapped[list["Task"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    proposed_tasks: Mapped[list["ProposedTask"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )

    __table_args__ = (CheckConstraint("email = lower(email)", name="email_lowercase"),)


class Task(Base):
    __tablename__ = "tasks"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(TITLE_MAX))
    description: Mapped[str | None] = mapped_column(Text)
    course: Mapped[str | None] = mapped_column(String(COURSE_MAX))
    due_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    due_date_only: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    due_date: Mapped[date | None] = mapped_column(Date)
    priority: Mapped[TaskPriority] = mapped_column(
        _enum_column(TaskPriority, "task_priority"), default=TaskPriority.MEDIUM
    )
    status: Mapped[TaskStatus] = mapped_column(
        _enum_column(TaskStatus, "task_status"), default=TaskStatus.TODO
    )
    category: Mapped[TaskCategory] = mapped_column(
        _enum_column(TaskCategory, "task_category"), default=TaskCategory.OTHER
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now, onupdate=utc_now)

    user: Mapped[User] = relationship(back_populates="tasks")

    __table_args__ = (
        CheckConstraint(_DEADLINE_SHAPE, name="deadline_shape"),
        # GET tasks lists one student's tasks by deadline.
        Index("ix_tasks_user_id_due_at", "user_id", "due_at"),
    )


class ProposedTask(Base):
    """A task the AI proposed. It becomes a Task only when the student confirms it."""

    __tablename__ = "proposed_tasks"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(TITLE_MAX))
    description: Mapped[str | None] = mapped_column(Text)
    course: Mapped[str | None] = mapped_column(String(COURSE_MAX))
    due_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    due_date_only: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    due_date: Mapped[date | None] = mapped_column(Date)
    priority: Mapped[TaskPriority] = mapped_column(
        _enum_column(TaskPriority, "task_priority"), default=TaskPriority.MEDIUM
    )
    category: Mapped[TaskCategory] = mapped_column(
        _enum_column(TaskCategory, "task_category"), default=TaskCategory.OTHER
    )
    # Documents arrive in Sprint 4; the foreign key is added with that table.
    source_document_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    evidence: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    # Set once, when confirmed; a proposal can be confirmed only once.
    confirmed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    confirmed_task_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("tasks.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)

    user: Mapped[User] = relationship(back_populates="proposed_tasks")

    __table_args__ = (CheckConstraint(_DEADLINE_SHAPE, name="deadline_shape"),)
