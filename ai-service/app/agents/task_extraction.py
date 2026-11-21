from ollama import Client

from app.config import OLLAMA_BASE_URL, OLLAMA_MODEL
from app.schemas.task import TaskExtraction


def extract_tasks(student_text: str) -> TaskExtraction:
    """Extract academic tasks from a student's text using Ollama."""

    if not student_text or not student_text.strip():
        return TaskExtraction(tasks=[])

    client = Client(host=OLLAMA_BASE_URL)

    response = client.chat(
        model=OLLAMA_MODEL,
        messages=[
            {
                "role": "system",
                "content": (
                    "You are an academic task extraction assistant for university students. "
                    "Read the entire message carefully and extract EVERY university/academic task mentioned, "
                    "even if the message also includes casual greetings or personal plans. "
                    "Skip personal activities (coffee, movies, gym, dinner) and include only academic coursework or university tasks. "

                    "For each academic task, provide: "
                    "- title: a concise title "
                    "- deadline: YYYY-MM-DD ONLY if explicitly stated for that specific task, otherwise null "
                    "- category: one of Assignment, Exam, Project, Quiz, Presentation, or Other "
                    "(use Other only for academic tasks like meeting an advisor or course registration). "

                    "DEADLINE RULES: "
                    "1. Evaluate each task independently. A date for one task NEVER applies to another task. "
                    "2. Never guess, calculate, or invent a date. If no date is stated for a task, deadline MUST be null. "

                    "Example 1: "
                    "Input: 'I need to prepare for my database exam' -> "
                    "{\"tasks\": [{\"title\": \"Database Exam Preparation\", \"deadline\": null, \"category\": \"Exam\"}]}. "

                    "Example 2: "
                    "Input: 'I have a history presentation on October 12, 2026 and I need to study for my math quiz.' -> "
                    "{\"tasks\": [{\"title\": \"History Presentation\", \"deadline\": \"2026-10-12\", \"category\": \"Presentation\"}, "
                    "{\"title\": \"Math Quiz Study\", \"deadline\": null, \"category\": \"Quiz\"}]}. "

                    "Example 3: "
                    "Input: 'Hey! Going to the gym at 5, also I have to finish my chemistry lab report by November 3, 2026, and meeting friends later.' -> "
                    "{\"tasks\": [{\"title\": \"Chemistry Lab Report\", \"deadline\": \"2026-11-03\", \"category\": \"Assignment\"}]}. "

                    "Example 4: "
                    "Input: 'What is the weather like today?' -> "
                    "{\"tasks\": []}."
                ),
            },
            {
                "role": "user",
                "content": student_text,
            },
        ],
        format=TaskExtraction.model_json_schema(),
        options={"temperature": 0},
    )

    return TaskExtraction.model_validate_json(response.message.content)