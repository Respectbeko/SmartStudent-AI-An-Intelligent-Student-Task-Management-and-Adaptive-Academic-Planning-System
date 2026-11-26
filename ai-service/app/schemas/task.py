
from datetime import date
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator


TaskCategory = Literal[
    "Assignment",
    "Exam",
    "Project",
    "Quiz",
    "Presentation",
    "Other",
]

TaskPriority = Literal[
    "Low",
    "Medium",
    "High",
]


class AcademicTask(BaseModel):
    title: str = Field(
        min_length=1,
        description="A clear, concise title for the academic task."
    )

    deadline: Optional[date] = Field(
        ...,
        description="The task deadline in YYYY-MM-DD format, or null if unknown."
    )

    category: TaskCategory = Field(
        description="The type of academic task."
    )

    priority: TaskPriority = Field(
        default="Medium",
        description=(
            "The task priority: High, Medium, or Low. "
            "Use the student's wording and available context. "
            "Default to Medium when priority is unclear."
        )
    )


    @field_validator("deadline", mode="before")
    @classmethod
    def validate_deadline(cls, value):
        if value is None or isinstance(value, date):
            return value

        if isinstance(value, str):
            try:
                return date.fromisoformat(value)
            except ValueError:
                return None

        return value

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        value = value.strip()

        if not value:
            raise ValueError("Task title cannot be empty.")

        return value


class TaskExtraction(BaseModel):
    tasks: list[AcademicTask] = Field(
        description="The academic tasks extracted from the student's input."
    )
