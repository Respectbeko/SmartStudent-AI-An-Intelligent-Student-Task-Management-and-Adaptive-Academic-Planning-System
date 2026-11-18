from datetime import date

from app.schemas.task import AcademicTask, TaskExtraction


def test_task_schema():
    task = AcademicTask(
        title="Database Assignment",
        deadline=date(2026, 11, 10),
        category="Assignment",
    )

    assert task.title == "Database Assignment"
    assert task.deadline == date(2026, 11, 10)
    assert task.category == "Assignment"


def test_task_without_deadline():
    task = AcademicTask(
        title="Networking Exam Preparation",
        category="Exam",
    )

    assert task.deadline is None


def test_task_extraction():
    extraction = TaskExtraction(
        tasks=[
            AcademicTask(
                title="Database Assignment",
                deadline=date(2026, 11, 10),
                category="Assignment",
            )
        ]
    )

    assert len(extraction.tasks) == 1

import pytest
from pydantic import ValidationError


def test_invalid_task_category():
    with pytest.raises(ValidationError):
        AcademicTask(
            title="Database Homework",
            category="Homework"
        )