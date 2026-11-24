import uuid
import enum
from datetime import datetime, timezone
from sqlalchemy import Column, String, Integer, Boolean, DateTime, ForeignKey, Text, Enum
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from app.database import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class TaskPriority(str, enum.Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class TaskStatus(str, enum.Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"


class TaskCategory(str, enum.Enum):
    ASSIGNMENT = "Assignment"
    EXAM = "Exam"
    PROJECT = "Project"
    QUIZ = "Quiz"
    PRESENTATION = "Presentation"
    OTHER = "Other"


class Student(Base):
    __tablename__ = "students"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email = Column(String(255), unique=True, index=True, nullable=False)
    full_name = Column(String(255), nullable=False)
    hashed_password = Column(String(255), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    tasks = relationship("Task", back_populates="student", cascade="all, delete-orphan")
    proposed_tasks = relationship("ProposedTask", back_populates="student", cascade="all, delete-orphan")
    availabilities = relationship("Availability", back_populates="student", cascade="all, delete-orphan")
    documents = relationship("Document", back_populates="student", cascade="all, delete-orphan")


class Task(Base):
    __tablename__ = "tasks"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    student_id = Column(UUID(as_uuid=True), ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    course = Column(String(100), nullable=True)
    category = Column(Enum(TaskCategory), default=TaskCategory.OTHER, nullable=False)
    priority = Column(Enum(TaskPriority), default=TaskPriority.MEDIUM, nullable=False)
    status = Column(Enum(TaskStatus), default=TaskStatus.PENDING, nullable=False)
    due_at = Column(DateTime(timezone=True), nullable=True)
    due_date_only = Column(Boolean, default=False, nullable=False)
    due_date = Column(String(10), nullable=True)  # "YYYY-MM-DD" when due_date_only=True
    estimated_minutes = Column(Integer, default=60, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    student = relationship("Student", back_populates="tasks")


class ProposedTask(Base):
    """Stores AI-extracted tasks awaiting student confirmation (Human-in-the-loop)."""
    __tablename__ = "proposed_tasks"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    student_id = Column(UUID(as_uuid=True), ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    course = Column(String(100), nullable=True)
    category = Column(Enum(TaskCategory), default=TaskCategory.OTHER, nullable=False)
    priority = Column(Enum(TaskPriority), default=TaskPriority.MEDIUM, nullable=False)
    due_at = Column(DateTime(timezone=True), nullable=True)
    due_date_only = Column(Boolean, default=False, nullable=False)
    due_date = Column(String(10), nullable=True)
    evidence = Column(Text, nullable=True)
    source_document_id = Column(UUID(as_uuid=True), nullable=True)
    is_confirmed = Column(Boolean, default=False, nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    student = relationship("Student", back_populates="proposed_tasks")


class Availability(Base):
    __tablename__ = "availabilities"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    student_id = Column(UUID(as_uuid=True), ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True)
    day_of_week = Column(Integer, nullable=False)  # 0=Monday .. 6=Sunday
    start_time_utc = Column(String(5), nullable=False)  # "HH:MM"
    end_time_utc = Column(String(5), nullable=False)    # "HH:MM"

    student = relationship("Student", back_populates="availabilities")


class Document(Base):
    __tablename__ = "documents"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    student_id = Column(UUID(as_uuid=True), ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True)
    filename = Column(String(255), nullable=False)
    file_type = Column(String(20), nullable=False)  # pdf, docx, xlsx, png, jpeg
    file_path = Column(String(512), nullable=False)
    file_size_bytes = Column(Integer, nullable=False)
    status = Column(String(20), default="processing", nullable=False)  # processing | ready | failed
    uploaded_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    student = relationship("Student", back_populates="documents")
