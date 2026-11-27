"""Database models.

Class, table and column names follow the backend's existing code (`Student`,
`student_id`, …). JSON field names and enum values follow docs/api-contract.md
(v0.4; study plans, free times and jobs v0.5); the API never exposes the internal names.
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
    JSON,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    false,
    text,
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


class StudyPlanStatus(enum.StrEnum):
    PROPOSED = "proposed"
    CONFIRMED = "confirmed"


class JobStatus(enum.StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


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
# Contract v0.5: optional, 15–1440 minutes; null means "not estimated".
ESTIMATED_MINUTES_MIN = 15
ESTIMATED_MINUTES_MAX = 1440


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
    study_plans: Mapped[list["StudyPlan"]] = relationship(
        back_populates="student", cascade="all, delete-orphan", passive_deletes=True
    )
    jobs: Mapped[list["Job"]] = relationship(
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
    # For the study planner (contract v0.5). Null: the planner estimates from the priority.
    estimated_minutes: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now, onupdate=utc_now)

    student: Mapped[Student] = relationship(back_populates="tasks")

    __table_args__ = (
        CheckConstraint(_DEADLINE_SHAPE, name="deadline_shape"),
        CheckConstraint(
            f"estimated_minutes IS NULL OR estimated_minutes BETWEEN {ESTIMATED_MINUTES_MIN}"
            f" AND {ESTIMATED_MINUTES_MAX}",
            name="estimated_minutes_range",
        ),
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
    # No foreign key on purpose: a proposal keeps it after its document is
    # deleted (contract "Backend decisions (Sprint 4)", 5).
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
    # The document extraction job's result it belongs to (null for text and chat).
    extraction_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("task_extractions.id", ondelete="SET NULL"), index=True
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
    # The sources of an assistant reply that relied on the student's documents.
    citations: Mapped[list["ChatCitation"]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True, order_by="ChatCitation.position"
    )

    __table_args__ = (
        UniqueConstraint("conversation_id", "position", name="uq_chat_messages_position"),
        # A retried message is found by the student's own id for it.
        UniqueConstraint("student_id", "client_message_id", name="uq_chat_messages_client_message_id"),
    )


class ChatCitation(Base):
    """One source of an assistant reply (contract Citation), checked by the backend."""

    __tablename__ = "chat_citations"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    message_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("chat_messages.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int] = mapped_column(Integer)
    # No foreign key: the reply keeps its sources after a document is deleted,
    # like proposals keep source_document_id.
    document_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    document_name: Mapped[str] = mapped_column(String(255))
    page: Mapped[int | None] = mapped_column(Integer)
    location: Mapped[str | None] = mapped_column(String(200))
    excerpt: Mapped[str] = mapped_column(Text)


class Availability(Base):
    """A weekly free time the planner may fill with study sessions (contract v0.5).

    Local wall-clock times in the student's time zone, stored as sent, so
    "Monday 09:00–12:00" stays 09:00–12:00 across daylight saving changes. The
    planner converts them with the request's zone for each date.
    """

    __tablename__ = "availabilities"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    student_id: Mapped[uuid.UUID] = _student_fk()
    day_of_week: Mapped[int] = mapped_column(Integer)  # 0 = Monday … 6 = Sunday
    start_time: Mapped[str] = mapped_column(String(5))  # local "HH:MM"
    end_time: Mapped[str] = mapped_column(String(5))  # local "HH:MM", after start, same day

    student: Mapped[Student] = relationship(back_populates="availabilities")

    __table_args__ = (
        CheckConstraint("day_of_week BETWEEN 0 AND 6", name="day_of_week_range"),
        # "HH:MM" strings sort like times, so this compares them correctly.
        CheckConstraint("length(start_time) = 5 AND length(end_time) = 5", name="time_format"),
        CheckConstraint("start_time < end_time", name="start_before_end"),
    )


class StudyPlan(Base):
    """A study plan (contract v0.5). Generated plans are `proposed` and expire
    after PROPOSAL_TTL_HOURS; confirming one replaces the student's confirmed
    plan, so each student has at most one."""

    __tablename__ = "study_plans"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    student_id: Mapped[uuid.UUID] = _student_fk()
    status: Mapped[StudyPlanStatus] = mapped_column(
        _enum_column(StudyPlanStatus, "study_plan_status"), default=StudyPlanStatus.PROPOSED
    )
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    daily_study_minutes: Mapped[int | None] = mapped_column(Integer)
    # The IANA zone the sessions were planned in (the request's X-Timezone).
    timezone: Mapped[str] = mapped_column(String(64))
    summary: Mapped[str | None] = mapped_column(Text)
    # False when the AI service gave no usable advice and the backend planned alone.
    used_ai: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    confirmed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)

    student: Mapped[Student] = relationship(back_populates="study_plans")
    sessions: Mapped[list["StudySession"]] = relationship(
        back_populates="plan",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="StudySession.start_at",
    )
    unscheduled: Mapped[list["UnscheduledTask"]] = relationship(
        back_populates="plan",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="UnscheduledTask.position",
    )

    __table_args__ = (
        CheckConstraint("start_date <= end_date", name="period_order"),
        # At most one confirmed plan per student, so two confirms at once can't both win.
        Index(
            "uq_study_plans_one_confirmed",
            "student_id",
            unique=True,
            sqlite_where=text("status = 'confirmed'"),
            postgresql_where=text("status = 'confirmed'"),
        ),
    )


class StudySession(Base):
    """One block of study time in a plan."""

    __tablename__ = "study_sessions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    plan_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("study_plans.id", ondelete="CASCADE"), index=True
    )
    # No foreign key on purpose: the contract lets a session point to a task
    # that was deleted since (the app then shows it without a link).
    task_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    title: Mapped[str] = mapped_column(String(TITLE_MAX))
    start_at: Mapped[datetime] = mapped_column(UTCDateTime)
    end_at: Mapped[datetime] = mapped_column(UTCDateTime)
    rationale: Mapped[str | None] = mapped_column(Text)

    plan: Mapped[StudyPlan] = relationship(back_populates="sessions")

    __table_args__ = (CheckConstraint("start_at < end_at", name="start_before_end"),)


class UnscheduledTask(Base):
    """An open task the planner couldn't (fully) fit into the plan's period."""

    __tablename__ = "study_plan_unscheduled"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    plan_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("study_plans.id", ondelete="CASCADE"), index=True
    )
    task_id: Mapped[uuid.UUID] = mapped_column(Uuid)  # no foreign key, like StudySession
    title: Mapped[str] = mapped_column(String(TITLE_MAX))
    reason: Mapped[str | None] = mapped_column(Text)
    position: Mapped[int] = mapped_column(Integer)

    plan: Mapped[StudyPlan] = relationship(back_populates="unscheduled")


class Job(Base):
    """Long-running work the app polls with `GET jobs/{id}` (contract "Jobs", v0.4).

    Finished jobs are kept for JOB_TTL_HOURS, then answered with 404.
    """

    __tablename__ = "jobs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    student_id: Mapped[uuid.UUID] = _student_fk()
    type: Mapped[str] = mapped_column(String(50))  # e.g. "study_plan_generation"
    status: Mapped[JobStatus] = mapped_column(
        _enum_column(JobStatus, "job_status"), default=JobStatus.QUEUED
    )
    # Set when succeeded; for study_plan_generation a study plan id.
    result_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    error_message: Mapped[str | None] = mapped_column(Text)  # student-readable, when failed
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now, onupdate=utc_now)

    student: Mapped[Student] = relationship(back_populates="jobs")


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
    # When the backend began sending it to the AI service (null while it waits its turn).
    processing_started_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    student: Mapped[Student] = relationship(back_populates="documents")

    __table_args__ = (
        CheckConstraint("file_size_bytes >= 0", name="file_size_not_negative"),
        CheckConstraint("page_count IS NULL OR page_count >= 0", name="page_count_not_negative"),
    )


class TaskExtraction(Base):
    """The result of a `task_extraction` job (contract "Jobs"): its proposals
    (ProposedTask.extraction_id) and warnings, read with `GET tasks/extract/{id}`
    until `expires_at`."""

    __tablename__ = "task_extractions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    student_id: Mapped[uuid.UUID] = _student_fk()
    document_id: Mapped[uuid.UUID] = mapped_column(Uuid)  # no foreign key, like proposals
    warnings: Mapped[list[str]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)

    proposed_tasks: Mapped[list[ProposedTask]] = relationship(order_by="ProposedTask.created_at")


class PendingDocumentDeletion(Base):
    """A deleted document whose chunks the AI service hasn't confirmed deleting
    yet. Retried until it answers (contract "Backend decisions (Sprint 4)", 5).

    No foreign keys: the row must outlive the document and even the student."""

    __tablename__ = "pending_document_deletions"

    document_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    student_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)
    last_attempt_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
