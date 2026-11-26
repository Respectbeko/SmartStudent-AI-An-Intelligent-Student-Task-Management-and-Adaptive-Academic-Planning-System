from typing import Literal, Optional
from uuid import UUID

from datetime import date, datetime
from pydantic import BaseModel, Field, field_validator, model_validator


TaskCategory = Literal[
    "Assignment",
    "Exam",
    "Project",
    "Quiz",
    "Presentation",
    "Other",
]

TaskPriority = Literal[
    "low",
    "medium",
    "high",
]


class TaskProposal(BaseModel):
    title: str = Field(min_length=1)

    description: Optional[str] = None
    course: Optional[str] = None

    category: Optional[TaskCategory] = None
    priority: Optional[TaskPriority] = None

    due_date: Optional[str] = None
    due_date_only: bool = False
    due_at: Optional[str] = None

    evidence: Optional[str] = Field(
        default=None,
        description=(
            "Reserved for Sprint 4. Must remain null in the current MVP."
        ),
    )
    source_document_id: Optional[UUID] = None

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        value = value.strip()

        if not value:
            raise ValueError("Task title cannot be empty.")

        return value

    @field_validator("due_date")
    @classmethod
    def validate_due_date(cls, value):
        if value is None:
            return value

        try:
            if len(value) != 10 or value[4] != "-" or value[7] != "-":
                raise ValueError

            date.fromisoformat(value)

        except ValueError:
            raise ValueError("due_date must be a valid YYYY-MM-DD date.")

        return value

    @field_validator("due_at")
    @classmethod
    def validate_due_at(cls, value):
        if value is None:
            return value

        try:
            parsed_datetime = datetime.fromisoformat(
                value.replace("Z", "+00:00")
            )
        except ValueError:
            raise ValueError("due_at must be a valid ISO-8601 timestamp.")

        if parsed_datetime.tzinfo is None:
            raise ValueError("due_at must include timezone information.")

        return value

    @model_validator(mode="after")
    def validate_deadline_consistency(self):
        if self.due_date is not None and self.due_at is not None:
            raise ValueError(
                "A proposal cannot contain both due_date and due_at."
            )

        if self.due_date is not None:
            if self.due_date_only is not True:
                raise ValueError(
                    "Date-only deadlines must have due_date_only=True."
                )

        elif self.due_at is not None:
            if self.due_date_only is not False:
                raise ValueError(
                    "Timed deadlines must have due_date_only=False."
                )

        else:
            if self.due_date_only is not False:
                raise ValueError(
                    "Proposals without a deadline must have due_date_only=False."
                )

        return self
    

class ProposalResponse(BaseModel):
    proposals: list[TaskProposal] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
