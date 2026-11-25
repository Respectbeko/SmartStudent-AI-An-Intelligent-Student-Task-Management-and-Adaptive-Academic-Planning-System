"""Database models.

Class, table and column names follow the backend's existing code (`Student`,
`student_id`, …). JSON field names and enum values follow docs/api-contract.md
(v0.4); the API never exposes the internal names.
"""

import enum
import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ColumnElement,
    Date,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    false,
)
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, UTCDateTime, utc_now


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


class DocumentStatus(enum.StrEnum):
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"


class ChatRole(enum.StrEnum):
    USER = "user"
    ASSISTANT = "assistant"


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
ESTIMATED_MINUTES_DEFAULT = 60


def _student_fk(*, index: bool = True) -> Mapped[uuid.UUID]:
    return mapped_column(ForeignKey("students.id", ondelete="CASCADE"), index=index)


class Student(Base):
    """A student account. The API calls it "User" (`auth/register`, `users/me`)."""

    __tablename__ = "students"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    # Stored lower-cased, so the unique constraint is case-insensitive.
    email: Mapped[str] = mapped_column(String(EMAIL_MAX), unique=True)
    full_name: Mapped[str] = mapped_column(String(FULL_NAME_MAX))
    hashed_password: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now, onupdate=utc_now)

    tasks: Mapped[list["Task"]] = relationship(
        back_populates="student", cascade="all, delete-orphan", passive_deletes=True
    )
    proposed_tasks: Mapped[list["ProposedTask"]] = relationship(
        back_populates="student", cascade="all, delete-orphan", passive_deletes=True
    )
    availabilities: Mapped[list["Availability"]] = relationship(
        back_populates="student", cascade="all, delete-orphan", passive_deletes=True
    )
    documents: Mapped[list["Document"]] = relationship(
        back_populates="student", cascade="all, delete-orphan", passive_deletes=True
    )
    conversations: Mapped[list["Conversation"]] = relationship(
        back_populates="student", cascade="all, delete-orphan", passive_deletes=True
    )

    __table_args__ = (CheckConstraint("email = lower(email)", name="email_lowercase"),)


class Task(Base):
    __tablename__ = "tasks"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    # Indexed through ix_tasks_student_id_due_at below.
    student_id: Mapped[uuid.UUID] = _student_fk(index=False)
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
    # For the study planner (Sprint 3). Not in the API contract yet.
    estimated_minutes: Mapped[int] = mapped_column(Integer, default=ESTIMATED_MINUTES_DEFAULT)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now, onupdate=utc_now)

    student: Mapped[Student] = relationship(back_populates="tasks")

    __table_args__ = (
        CheckConstraint(_DEADLINE_SHAPE, name="deadline_shape"),
        CheckConstraint("estimated_minutes BETWEEN 5 AND 1440", name="estimated_minutes_range"),
        # GET tasks lists one student's tasks by deadline.
        Index("ix_tasks_student_id_due_at", "student_id", "due_at"),
    )


class ProposedTask(Base):
    """A task the AI proposed. It becomes a Task only when the student confirms it."""

    __tablename__ = "proposed_tasks"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    student_id: Mapped[uuid.UUID] = _student_fk()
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
    # The foreign key to documents is added once documents are processed (Sprint 4).
    source_document_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    evidence: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    # Set once, when confirmed; a proposal can be confirmed only once.
    confirmed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    confirmed_task_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("tasks.id", ondelete="SET NULL")
    )
    # The chat reply that proposed it (null for tasks/extract). Deleting the
    # conversation keeps the proposal until it expires.
    chat_message_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("chat_messages.id", ondelete="SET NULL"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)

    student: Mapped[Student] = relationship(back_populates="proposed_tasks")
    chat_message: Mapped["ChatMessage | None"] = relationship(back_populates="proposed_tasks")

    __table_args__ = (CheckConstraint(_DEADLINE_SHAPE, name="deadline_shape"),)

    @hybrid_property
    def is_confirmed(self) -> bool:
        """True once confirmed. Works in Python and in queries
        (`select(ProposedTask).where(~ProposedTask.is_confirmed)`)."""
        return self.confirmed_at is not None

    @is_confirmed.inplace.setter
    def _is_confirmed_setter(self, value: bool) -> None:
        if value and self.confirmed_at is None:
            self.confirmed_at = utc_now()
        elif not value:
            self.confirmed_at = None

    @is_confirmed.inplace.expression
    @classmethod
    def _is_confirmed_expression(cls) -> ColumnElement[bool]:
        return cls.confirmed_at.is_not(None)


class Conversation(Base):
    """A chat conversation. It expires after CHAT_CONVERSATION_TTL_DAYS without a
    message (contract v0.4); the API then answers 404 for it."""

    __tablename__ = "conversations"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    student_id: Mapped[uuid.UUID] = _student_fk()
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)
    last_message_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)

    student: Mapped[Student] = relationship(back_populates="conversations")
    messages: Mapped[list["ChatMessage"]] = relationship(
        back_populates="conversation",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ChatMessage.position",
    )


class ChatMessage(Base):
    """One message of a conversation: the student's or the assistant's reply.

    Both are stored together, only after the AI answered, so every user message
    has its reply right after it (`position` + 1).
    """

    __tablename__ = "chat_messages"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    student_id: Mapped[uuid.UUID] = _student_fk(index=False)
    # Order within the conversation: 0, 1, 2, … (user, assistant, user, …).
    position: Mapped[int] = mapped_column(Integer)
    role: Mapped[ChatRole] = mapped_column(_enum_column(ChatRole, "chat_role"))
    content: Mapped[str] = mapped_column(Text)
    # The app's id for a user message, the same on every retry (contract v0.4).
    client_message_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)

    conversation: Mapped[Conversation] = relationship(back_populates="messages")
    proposed_tasks: Mapped[list[ProposedTask]] = relationship(
        back_populates="chat_message", order_by="ProposedTask.created_at"
    )

    __table_args__ = (
        UniqueConstraint("conversation_id", "position", name="uq_chat_messages_position"),
        # A retried message is found by the student's own id for it.
        UniqueConstraint("student_id", "client_message_id", name="uq_chat_messages_client_message_id"),
    )

    @property
    def citations(self) -> list[object]:
        # Citations come with documents (Sprint 4); until then there are none.
        return []


class Availability(Base):
    """A weekly time slot the student can study in (study planner, Sprint 3)."""

    __tablename__ = "availabilities"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    student_id: Mapped[uuid.UUID] = _student_fk()
    day_of_week: Mapped[int] = mapped_column(Integer)  # 0 = Monday … 6 = Sunday
    start_time_utc: Mapped[str] = mapped_column(String(5))  # "HH:MM"
    end_time_utc: Mapped[str] = mapped_column(String(5))  # "HH:MM", after start

    student: Mapped[Student] = relationship(back_populates="availabilities")

    __table_args__ = (
        CheckConstraint("day_of_week BETWEEN 0 AND 6", name="day_of_week_range"),
        # "HH:MM" strings sort like times, so this compares them correctly.
        CheckConstraint("length(start_time_utc) = 5 AND length(end_time_utc) = 5", name="time_format"),
        CheckConstraint("start_time_utc < end_time_utc", name="start_before_end"),
    )


class Document(Base):
    """An uploaded file (contract "Documents", Sprint 4)."""

    __tablename__ = "documents"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    student_id: Mapped[uuid.UUID] = _student_fk()
    filename: Mapped[str] = mapped_column(String(255))
    # The MIME type, e.g. "application/pdf" (contract `content_type`).
    content_type: Mapped[str] = mapped_column(String(100))
    file_path: Mapped[str] = mapped_column(String(512))  # server-side storage; never sent to the app
    file_size_bytes: Mapped[int] = mapped_column(Integer)
    status: Mapped[DocumentStatus] = mapped_column(
        _enum_column(DocumentStatus, "document_status"), default=DocumentStatus.PROCESSING
    )
    page_count: Mapped[int | None] = mapped_column(Integer)  # null for XLSX and images
    error_message: Mapped[str | None] = mapped_column(Text)  # student-readable, when failed
    uploaded_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)

    student: Mapped[Student] = relationship(back_populates="documents")

    __table_args__ = (
        CheckConstraint("file_size_bytes >= 0", name="file_size_not_negative"),
        CheckConstraint("page_count IS NULL OR page_count >= 0", name="page_count_not_negative"),
    )
