import json
import logging
import re
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

import httpx
from ollama import Client, ResponseError
from pydantic import ValidationError

from app.chat_history import prepare_history
from app.config import (
    OLLAMA_BASE_URL,
    OLLAMA_MODEL,
    OLLAMA_TIMEOUT_SECONDS,
)
from app.errors import OllamaUnavailableError
from app.schemas.proposal import ProposalResponse, TaskProposal
from app.schemas.task import TaskExtraction


logger = logging.getLogger(__name__)


def _ollama_chat(
    messages: list[dict[str, str]],
    response_format: dict | None,
    timeout: float | None = None,
    options: dict | None = None,
) -> str:
    """Call Ollama with a bounded timeout and a safe failure mode.

    `response_format` is a JSON schema for structured answers, or None for
    plain text. `timeout` defaults to OLLAMA_TIMEOUT_SECONDS.

    Connection problems, server/model errors, and timeouts become
    `OllamaUnavailableError`, which the endpoint maps to a 503. Logs contain
    only the failure kind, never the student's text or the model's output.
    """

    client = Client(
        host=OLLAMA_BASE_URL,
        timeout=timeout or OLLAMA_TIMEOUT_SECONDS,
    )

    try:
        response = client.chat(
            model=OLLAMA_MODEL,
            messages=messages,
            format=response_format,
            options={"temperature": 0, **(options or {})},
        )
    except ResponseError as error:
        logger.warning(
            "Ollama returned an error response (status=%s).",
            getattr(error, "status_code", "unknown"),
        )
        raise OllamaUnavailableError() from error
    except ConnectionError as error:
        logger.warning("Ollama is unreachable.")
        raise OllamaUnavailableError() from error
    except httpx.TimeoutException as error:
        logger.warning("Ollama request timed out.")
        raise OllamaUnavailableError() from error
    except httpx.HTTPError as error:
        logger.warning(
            "Ollama HTTP request failed (%s).",
            type(error).__name__,
        )
        raise OllamaUnavailableError() from error

    message = getattr(response, "message", None)
    content = getattr(message, "content", None)

    if not isinstance(content, str) or not content.strip():
        logger.warning("Ollama returned an empty response.")
        return ""

    return content


def _build_time_context(
    timezone_name: str,
    current_time_utc: str,
) -> str:
    """Convert the backend's UTC time into the student's local time."""

    utc_datetime = datetime.fromisoformat(
        current_time_utc.replace("Z", "+00:00")
    )

    if utc_datetime.tzinfo is None:
        raise ValueError("current_time_utc must include timezone information.")

    utc_datetime = utc_datetime.astimezone(timezone.utc)

    local_datetime = utc_datetime.astimezone(
        ZoneInfo(timezone_name)
    )

    return (
        f"Current UTC time: {utc_datetime.isoformat()}\n"
        f"Student timezone: {timezone_name}\n"
        f"Current student local date and time: {local_datetime.isoformat()}"
    )


def extract_tasks(student_text: str) -> TaskExtraction:
    """Extract academic tasks from a student's text using Ollama."""

    if not student_text or not student_text.strip():
        return TaskExtraction(tasks=[])

    content = _ollama_chat(
        messages=[
            {
                "role": "system",
                "content": (
                    "You are an academic task extraction assistant for university students. "
                    "Read the entire message carefully and extract EVERY university/academic task mentioned, "
                    "even if the message also includes casual greetings or personal plans. "
                    "Skip personal activities (coffee, movies, gym, dinner) and include only academic coursework or university tasks. "
                    "IMPORTANT: Do not create a task if the student's description is too vague to identify "
                    "what the academic task actually is. For example, 'I need to finish something for university' "
                    "does not provide enough information to create a task. In such cases, return no task. "
                    "Never invent generic task titles such as 'University Work' or 'Academic Task'. "

                    "For each academic task, provide: "
                    "- title: a concise title "
                    "- deadline: YYYY-MM-DD ONLY if explicitly stated for that specific task, otherwise null "
                    "- category: one of Assignment, Exam, Project, Quiz, Presentation, or Other "
                    "(use Other only for academic tasks like meeting an advisor or course registration) "
                    "- priority: one of High, Medium, or Low "

                    "PRIORITY RULES: "
                    "1. The default priority MUST be Medium unless the student explicitly expresses a different priority. "
                    "2. Use High ONLY when the student explicitly describes the task as urgent, very important, critical, or high priority. "
                    "3. Use Low ONLY when the student explicitly describes the task as unimportant, low priority, or not urgent. "
                    "4. A task being an exam, assignment, project, or having a deadline does NOT make it High priority. "
                    "5. A deadline being close does NOT automatically make a task High priority. "
                    "6. Never infer priority from the task category or deadline alone. "
                    "7. Evaluate each task independently. "

                    "Priority Example: "
                    "Input: 'I have an exam tomorrow and an assignment due next week.' -> "
                    "{\"tasks\": [{\"title\": \"Exam\", \"deadline\": null, \"category\": \"Exam\", \"priority\": \"Medium\"}, "
                    "{\"title\": \"Assignment\", \"deadline\": null, \"category\": \"Assignment\", \"priority\": \"Medium\"}]}. "

                    "DEADLINE RULES: "
                    "1. Evaluate each task independently. A date for one task NEVER applies to another task. "
                    "2. Never guess, calculate, or invent a date. If no date is stated for a task, deadline MUST be null. "

                    "Example 1: "
                    "Input: 'I need to prepare for my database exam' -> "
                    "{\"tasks\": [{\"title\": \"Database Exam Preparation\", \"deadline\": null, \"category\": \"Exam\", \"priority\": \"Medium\"}]}. "

                    "Example 2: "
                    "Input: 'I have a history presentation on October 12, 2026 and I need to study for my math quiz.' -> "
                    "{\"tasks\": [{\"title\": \"History Presentation\", \"deadline\": \"2026-10-12\", \"category\": \"Presentation\", \"priority\": \"Medium\"}, "
                    "{\"title\": \"Math Quiz Study\", \"deadline\": null, \"category\": \"Quiz\", \"priority\": \"Medium\"}]}. "

                    "Example 3: "
                    "Input: 'I urgently need to finish my chemistry lab report by November 3, 2026.' -> "
                    "{\"tasks\": [{\"title\": \"Chemistry Lab Report\", \"deadline\": \"2026-11-03\", \"category\": \"Assignment\", \"priority\": \"High\"}]}. "

                    "Example 4: "
                    "Input: 'My history essay is not urgent and can wait. My programming project is very important and urgent.' -> "
                    "{\"tasks\": [{\"title\": \"History Essay\", \"deadline\": null, \"category\": \"Assignment\", \"priority\": \"Low\"}, "
                    "{\"title\": \"Programming Project\", \"deadline\": null, \"category\": \"Project\", \"priority\": \"High\"}]}. "

                    "Example 5: "
                    "Input: 'Hey! Going to the gym at 5, also I have to finish my chemistry lab report by November 3, 2026, and meeting friends later.' -> "
                    "{\"tasks\": [{\"title\": \"Chemistry Lab Report\", \"deadline\": \"2026-11-03\", \"category\": \"Assignment\", \"priority\": \"Medium\"}]}. "

                    "Example 6: "
                    "Input: 'What is the weather like today?' -> "
                    "{\"tasks\": []}."
                ),
            },
            {
                "role": "user",
                "content": student_text,
            },
        ],
        response_format=TaskExtraction.model_json_schema(),
    )

    try:
        result = TaskExtraction.model_validate_json(content)

    except ValidationError:
        logger.warning("Task extraction response could not be validated.")
        return TaskExtraction(tasks=[])

    # Remove tasks with generic titles that do not identify
    # a specific academic activity.
    generic_titles = {
        "university work",
        "academic work",
        "academic task",
        "university task",
        "school work",
    }

    result = TaskExtraction(
        tasks=[
            task for task in result.tasks
            if task.title.strip().casefold() not in generic_titles
        ]
    )

    # Correct obvious exam classifications based on the extracted title.
    corrected_tasks = []

    for task in result.tasks:
        category = task.category

        if re.search(r"\b(exam|examination|midterm)\b", task.title, re.IGNORECASE):
            category = "Exam"

        corrected_tasks.append(
            task.model_copy(update={"category": category})
        )

    result = TaskExtraction(tasks=corrected_tasks)

    
    # Assign priorities only when they are explicitly associated
    # with the individual task.
    clauses = re.split(
        r"(?<=[.!?])\s+|\b(?:but|whereas|while)\b",
        student_text,
        flags=re.IGNORECASE
    )

    updated_tasks = []

    generic_words = {
        "assignment", "exam", "examination", "midterm",
        "project", "quiz", "presentation", "preparation",
        "study", "task", "report", "essay"
    }

    for task in result.tasks:
        title_words = set(re.findall(r"[a-z]+", task.title.lower()))
        identifying_words = title_words - generic_words

        # Use the category if the title has no identifying words.
        if not identifying_words:
            identifying_words = {task.category.lower()}

        matching_clauses = [
            clause for clause in clauses
            if any(
                re.search(r"\b" + re.escape(word) + r"\b", clause, re.IGNORECASE)
                for word in identifying_words
            )
        ]

        matching_text = " ".join(matching_clauses)

        if re.search(
            r"\b(low priority|unimportant|not urgent)\b",
            matching_text,
            re.IGNORECASE
        ):
            priority = "Low"

        elif re.search(
            r"\b(urgent|urgently|very important|critical|high priority)\b",
            matching_text,
            re.IGNORECASE
        ):
            priority = "High"

        else:
            priority = "Medium"

        updated_tasks.append(
            task.model_copy(update={"priority": priority})
        )

    result = TaskExtraction(tasks=updated_tasks)
    return result


def extract_task_proposals(
    student_text: str,
    timezone_name: str,
    current_time_utc: str,
    history: list | None = None,
) -> ProposalResponse:
    """Extract academic task proposals using the backend's time context.

    `history` is the conversation so far, oldest first, as sent by the
    backend. It is bounded and passed to the model before the current
    message, so follow-ups such as "the second one is due Friday" can be
    understood. It is not used to generate a conversational reply.
    """

    if not student_text or not student_text.strip():
        return ProposalResponse()

    time_context = _build_time_context(
        timezone_name,
        current_time_utc,
    )

    messages: list[dict[str, str]] = [
        {
            "role": "system",
            "content": (
                "You are an academic task proposal extraction assistant. "
                "Extract every clearly identifiable university or academic task. "
                "Ignore personal activities and casual conversation. "
                "Do not create tasks from vague descriptions. "
                "Never invent task details or deadlines. "
                "Use the earlier conversation only to understand the current "
                "message. Extract tasks only from the current user message; "
                "do not re-extract tasks that were already discussed earlier.\n\n"

                f"{time_context}\n\n"

                "Return a JSON object with exactly these top-level fields: "
                "proposals and warnings.\n\n"

                "Each proposal must contain the following fields when known:\n"
                "- title: concise task title (required).\n"
                "- description: string or null.\n"
                "- course: course name or null.\n"
                "- category: Assignment, Exam, Project, Quiz, Presentation, Other, or null.\n"
                "- priority: low, medium, high, or null.\n"
                "- due_date: YYYY-MM-DD or null.\n"
                "- due_date_only: true or false.\n"
                "- due_at: ISO-8601 timestamp with timezone information, or null.\n"
                "- evidence: always null for the current MVP.\n"
                "- source_document_id: UUID or null.\n"
                "Only title is required. Do not invent missing information.\n\n"

                "DEADLINE RULES:\n"
                "1. Use the supplied current time and student timezone "
                "to interpret relative dates such as tomorrow and next Friday.\n"
                "2. Never invent a deadline when none is stated.\n"
                "3. For a date-only deadline, set due_date to YYYY-MM-DD, "
                "due_date_only to true, and due_at to null.\n"
                "4. For an exact date and time, set due_date to null, "
                "due_date_only to false, and due_at to an ISO-8601 timestamp "
                "that includes timezone information. Convert the student's local time "
                "using the supplied timezone.\n"
                "5. When there is no deadline, set due_date and due_at to null "
                "and due_date_only to false.\n"
                "6. A date or time mentioned for one task must not be applied "
                "to another task unless the message clearly connects them.\n\n"
                "7. A date-only deadline does not require a due_at timestamp. "
                "Do not generate a warning just because due_at is null "
                "when the deadline is date-only or absent.\n"
                "8. Do not generate warnings for fields that are correctly null "
                "according to these deadline rules.\n\n"

                "PRIORITY RULES:\n"
                "1. Default to medium.\n"
                "2. Use high only when the student explicitly says urgent, "
                "very important, critical, or high priority.\n"
                "3. Use low only when the student explicitly says unimportant, "
                "low priority, or not urgent.\n"
                "4. Evaluate each task independently.\n\n"

                "If no identifiable academic tasks are present, return "
                "an empty proposals list.\n\n"

                "WARNING RULES:\n"
                "1. Only include warnings when important information is genuinely "
                "ambiguous or cannot be determined.\n"
                "2. Do not warn about titles or course names that you reasonably "
                "derive from the student's message.\n"
                "3. Do not warn about optional fields being null.\n"
                "4. Do not explain your extraction decisions in warnings.\n"
                "5. If there are no genuine problems, return an empty warnings list.\n"
            ),
        }
    ]

    # Earlier turns come before the current message; a duplicate of the
    # current message is dropped by prepare_history.
    messages.extend(
        prepare_history(history, current_message=student_text)
    )
    messages.append({"role": "user", "content": student_text})

    raw_content = _ollama_chat(
        messages=messages,
        response_format=ProposalResponse.model_json_schema(),
    )

    return parse_proposal_response(raw_content)


UNREADABLE_RESPONSE_WARNING = (
    "The AI response could not be validated. Please try again."
)

_CATEGORY_SPELLING = {
    value.casefold(): value
    for value in (
        "Assignment", "Exam", "Project", "Quiz", "Presentation", "Other",
    )
}


def _normalise_proposal(proposal: dict) -> dict:
    """Fix spellings and deadline flags the model often gets slightly wrong.

    Nothing is invented: a category or priority that can't be mapped becomes
    null (the backend then uses its defaults), and a date wins over a time
    when the model sends both.
    """

    proposal = dict(proposal)

    category = proposal.get("category")
    if isinstance(category, str):
        proposal["category"] = _CATEGORY_SPELLING.get(
            category.strip().casefold()
        )

    priority = proposal.get("priority")
    if isinstance(priority, str):
        priority = priority.strip().casefold()
        proposal["priority"] = (
            priority if priority in {"low", "medium", "high"} else None
        )

    due_date, due_at, deadline_unreadable = _read_deadline(
        proposal.get("due_date"), proposal.get("due_at")
    )
    proposal["due_date"] = due_date
    proposal["due_at"] = due_at
    proposal["due_date_only"] = due_date is not None
    proposal["_deadline_unreadable"] = deadline_unreadable

    # Evidence is reserved for Sprint 4 documents.
    proposal["evidence"] = None
    return proposal


def _as_date(value: str) -> str | None:
    """`value` as a YYYY-MM-DD date, or None."""

    if len(value) != 10:
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        return None


def _as_instant(value: str) -> str | None:
    """`value` as an ISO-8601 time with an offset, or None.

    A time without an offset is not guessed: the model was told to convert
    the student's local time, so a missing offset means it didn't.
    """

    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return value


def _read_deadline(raw_date, raw_at) -> tuple[str | None, str | None, bool]:
    """The deadline as (due_date, due_at), and whether one that was sent
    couldn't be read.

    A date wins over a time. A date or a time put in the other field is
    moved. Anything unreadable becomes "no deadline" so the task itself is
    kept and the student adds the deadline; nothing is invented.
    """

    date_text = raw_date.strip() if isinstance(raw_date, str) else None
    at_text = raw_at.strip() if isinstance(raw_at, str) else None
    sent = bool(date_text or at_text) or (
        raw_date is not None and not isinstance(raw_date, str)
    ) or (raw_at is not None and not isinstance(raw_at, str))

    for text in (date_text, at_text):
        if text and (day := _as_date(text)):
            return day, None, False

    for text in (at_text, date_text):
        if text and (instant := _as_instant(text)):
            return None, instant, False

    return None, None, sent


def _deadline_warning(title: str) -> str:
    # The same wording the backend uses for a deadline it can't read.
    return (
        f"The deadline of “{title}” couldn't be read, "
        "so it has none. Please add it."
    )


def parse_proposal_response(raw_content: str) -> ProposalResponse:
    """The model's JSON answer as checked proposals.

    Each proposal is validated on its own, so one unreadable proposal (for
    example a deadline without a time zone) is left out with a warning
    instead of discarding every other proposal in the answer.
    """

    try:
        raw_data = json.loads(raw_content)
    except json.JSONDecodeError:
        raw_data = None

    if not isinstance(raw_data, dict):
        logger.warning("Task proposal response could not be validated.")
        return ProposalResponse(warnings=[UNREADABLE_RESPONSE_WARNING])

    raw_proposals = raw_data.get("proposals") or []
    raw_warnings = raw_data.get("warnings") or []

    if not isinstance(raw_proposals, list):
        logger.warning("Task proposal response could not be validated.")
        return ProposalResponse(warnings=[UNREADABLE_RESPONSE_WARNING])

    proposals: list[TaskProposal] = []
    deadline_warnings: list[str] = []
    unreadable = 0

    for item in raw_proposals:
        if not isinstance(item, dict):
            unreadable += 1
            continue

        normalised = _normalise_proposal(item)
        deadline_unreadable = normalised.pop("_deadline_unreadable")

        try:
            proposal = TaskProposal.model_validate(normalised)
        except ValidationError:
            unreadable += 1
            continue

        proposals.append(proposal)
        if deadline_unreadable:
            deadline_warnings.append(_deadline_warning(proposal.title))

    warnings = (
        [w for w in raw_warnings if isinstance(w, str) and w.strip()]
        if isinstance(raw_warnings, list)
        else []
    )
    warnings.extend(deadline_warnings)

    if unreadable:
        logger.warning(
            "%d task proposal(s) could not be validated.", unreadable
        )
        warnings.append(
            "1 suggested task couldn't be read and was left out."
            if unreadable == 1
            else f"{unreadable} suggested tasks couldn't be read "
            "and were left out."
        )

    return ProposalResponse(proposals=proposals, warnings=warnings)
