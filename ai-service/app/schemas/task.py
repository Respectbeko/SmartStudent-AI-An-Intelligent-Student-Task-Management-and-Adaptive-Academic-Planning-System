from datetime import date
from typing import Literal, Optional

from pydantic import BaseModel, Field


TaskCategory = Literal[
    "Assignment",
    "Exam",
    "Project",
    "Quiz",
    "Presentation",
    "Other",
]


class AcademicTask(BaseModel):
    title: str = Field(
        description="A clear, concise title for the academic task."
    )

    deadline: Optional[date] = Field(
        default=None,
        description="The task deadline in YYYY-MM-DD format, if known."
    )

    category: TaskCategory = Field(
        description="The type of academic task."
    )


class TaskExtraction(BaseModel):
    tasks: list[AcademicTask] = Field(
        description="The academic tasks extracted from the student's input."
    )
