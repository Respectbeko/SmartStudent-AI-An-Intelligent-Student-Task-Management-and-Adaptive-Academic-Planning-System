
from datetime import date

import pytest
from pydantic import ValidationError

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
        deadline=None,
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


def test_invalid_task_category():
    with pytest.raises(ValidationError):
        AcademicTask(
            title="Database Homework",
            deadline=None,
            category="Homework",
        )


def test_empty_task_title():
    with pytest.raises(ValidationError):
        AcademicTask(
            title="   ",
            deadline=None,
            category="Assignment",
        )


def test_task_title_whitespace_is_trimmed():
    task = AcademicTask(
        title="  Database Assignment  ",
        deadline=None,
        category="Assignment",
    )

    assert task.title == "Database Assignment"
