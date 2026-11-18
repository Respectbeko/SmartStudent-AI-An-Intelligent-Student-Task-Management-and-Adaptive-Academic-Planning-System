from datetime import date

from app.agents.task_extraction import extract_tasks


def test_extract_tasks():
    student_message = (
        "I have a database assignment due on November 10, 2026 "
        "and a networking exam on November 15, 2026."
    )

    result = extract_tasks(student_message)

    assert len(result.tasks) == 2

    assert "database" in result.tasks[0].title.lower()
    assert result.tasks[0].category == "Assignment"
    assert result.tasks[0].deadline == date(2026, 11, 10)

    assert "networking" in result.tasks[1].title.lower()
    assert result.tasks[1].category == "Exam"
    assert result.tasks[1].deadline == date(2026, 11, 15)

def test_extract_task_without_deadline():
    student_message = "I need to prepare for my database exam."

    result = extract_tasks(student_message)

    assert len(result.tasks) == 1
    assert result.tasks[0].deadline is None
    assert result.tasks[0].category == "Exam"

    print("\nExtracted tasks:")
    for task in result.tasks:
        print(task.model_dump())

def test_extract_multiple_task_categories():
    student_message = (
        "I have a database assignment due on November 10, 2026, "
        "a networking exam on November 15, 2026, "
        "and a software engineering project due on November 20, 2026."
    )

    result = extract_tasks(student_message)

    assert len(result.tasks) == 3

    categories = [task.category for task in result.tasks]

    assert "Assignment" in categories
    assert "Exam" in categories
    assert "Project" in categories

def test_extract_no_academic_tasks():
    student_message = "What's the weather like today?"

    result = extract_tasks(student_message)

    assert len(result.tasks) == 0

def test_extract_mixed_deadlines():
    student_message = (
        "I have a software engineering presentation on December 5, 2026, "
        "and I also need to study for my algorithms quiz."
    )

    result = extract_tasks(student_message)

    print("\nMixed deadline tasks:")
    for task in result.tasks:
        print(task.model_dump())

    assert len(result.tasks) == 2

    tasks_by_category = {task.category: task for task in result.tasks}

    assert "Presentation" in tasks_by_category
    presentation = tasks_by_category["Presentation"]
    assert "presentation" in presentation.title.lower() or "software" in presentation.title.lower()
    assert presentation.deadline == date(2026, 12, 5)

    assert "Quiz" in tasks_by_category
    quiz = tasks_by_category["Quiz"]
    assert "quiz" in quiz.title.lower() or "algorithms" in quiz.title.lower()
    assert quiz.deadline is None

def test_extract_empty_message():
    assert extract_tasks("").tasks == []
    assert extract_tasks("   \n\t  ").tasks == []


def test_extract_academic_with_unrelated_chatter():
    student_message = (
        "Hey! I'm grabbing coffee with Sara at 4 PM, "
        "also I need to submit my operating systems lab report by November 25, 2026, "
        "and tonight I'm watching a movie."
    )

    result = extract_tasks(student_message)

    print("\nChatter + academic task:")
    for task in result.tasks:
        print(task.model_dump())

    assert len(result.tasks) == 1
    assert "operating systems" in result.tasks[0].title.lower() or "lab" in result.tasks[0].title.lower()
    assert result.tasks[0].deadline == date(2026, 11, 25)