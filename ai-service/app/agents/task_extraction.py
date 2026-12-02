import json
import logging
import re
from datetime import date, datetime, time, timedelta, timezone
from typing import Literal
from zoneinfo import ZoneInfo

import httpx
from ollama import Client, ResponseError
from pydantic import BaseModel, Field, ValidationError

from app.agents.deadline_words import (
    MONTHS,
    appears_in,
    resolve_date,
    resolve_time,
    split_date_and_time,
    time_after,
)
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
    response_format: dict | str | None,
    timeout: float | None = None,
    options: dict | None = None,
) -> str:
    """Call Ollama with a bounded timeout and a safe failure mode.

    `response_format` is a JSON schema for structured answers, "json" for
    any JSON object, or None for plain text. `timeout` defaults to
    OLLAMA_TIMEOUT_SECONDS.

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
    finally:
        # One client per call: close its connection, or every chat message
        # leaves a socket to Ollama open.
        close = getattr(client, "close", None)
        if callable(close):
            close()

    message = getattr(response, "message", None)
    content = getattr(message, "content", None)

    if not isinstance(content, str) or not content.strip():
        logger.warning("Ollama returned an empty response.")
        return ""

    return content


def _build_time_context(
    timezone_name: str,
    current_time_utc: str,
    calendar: bool = True,
) -> str:
    """Convert the backend's UTC time into the student's local time.

    With `calendar`, the next four weeks are listed too, so the model can
    look dates up in a chat answer instead of calculating them."""

    local_datetime = _local_now(timezone_name, current_time_utc)
    utc_datetime = local_datetime.astimezone(timezone.utc)

    context = (
        f"Current UTC time: {utc_datetime.isoformat()}\n"
        f"Student timezone: {timezone_name}\n"
        f"Current student local date and time: {local_datetime.isoformat()}\n"
        f"Today is {local_datetime:%A}."
    )
    if calendar:
        context += (
            "\n\nCALENDAR (look dates up here; never calculate them):\n"
            + _calendar(local_datetime.date())
        )
    return context


def _local_now(timezone_name: str, current_time_utc: str) -> datetime:
    """The backend's current UTC time in the student's time zone."""

    utc_datetime = datetime.fromisoformat(
        current_time_utc.replace("Z", "+00:00")
    )

    if utc_datetime.tzinfo is None:
        raise ValueError("current_time_utc must include timezone information.")

    return utc_datetime.astimezone(ZoneInfo(timezone_name))


CALENDAR_DAYS = 28


def _calendar(today: date) -> str:
    """The next four weeks, one line per day, so a small model can look up
    "tomorrow" or "next Friday" instead of doing date arithmetic (which
    qwen2.5:3b gets wrong most of the time)."""

    next_monday = today + timedelta(days=7 - today.weekday())
    lines = []
    for offset in range(CALENDAR_DAYS):
        day = today + timedelta(days=offset)
        label = {0: " (today)", 1: " (tomorrow)"}.get(offset, "")
        if next_monday <= day < next_monday + timedelta(days=7):
            # "next Friday" is this one (app/agents/deadline_words.py).
            label += " (next week)"
        lines.append(f"- {day:%A} {day.isoformat()}{label}")
    return "\n".join(lines)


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
    updated_tasks = [
        task.model_copy(
            update={
                "priority": explicit_priority(
                    task.title, task.category, student_text
                ).capitalize()
            }
        )
        for task in result.tasks
    ]

    result = TaskExtraction(tasks=updated_tasks)
    return result


_PRIORITY_CLAUSES = re.compile(
    r"(?<=[.!?;])\s+|\s*,\s*|\s+(?:but|whereas|while|and|also)\s+",
    re.IGNORECASE,
)
_GENERIC_TITLE_WORDS = {
    "assignment", "exam", "examination", "midterm",
    "project", "quiz", "presentation", "preparation",
    "study", "task", "report", "essay", "homework", "lab", "final",
    "my", "the", "a", "an", "for", "of", "to",
}
_TASK_NOUNS = {
    "assignment", "exam", "examination", "midterm", "final", "project",
    "quiz", "presentation", "report", "essay", "homework", "lab", "thesis",
    "paper", "coursework", "test",
}
# Checked before _HIGH_PRIORITY, so "isn't urgent" and "not very important"
# are low even though they contain "urgent" / "very important".
_LOW_PRIORITY = re.compile(
    r"\b(low priority|unimportant|can wait|no rush|"
    r"(?:not|isn['’]t|aren['’]t|wasn['’]t)\s+"
    r"(?:(?:that|very|too|really|so)\s+)?(?:urgent|important))\b",
    re.IGNORECASE,
)
_HIGH_PRIORITY = re.compile(
    r"\b(urgent|urgently|very important|critical|high priority|asap)\b",
    re.IGNORECASE,
)


# "the second one", "the last one", "the final one": a message that points
# at one earlier task instead of naming one.
_ORDINAL_FOLLOWUP = re.compile(
    r"\bthe\s+(first|second|third|last|final)\s+one\b", re.IGNORECASE
)

# Which task an ordinal points at, oldest first as the model lists them.
_ORDINALS = {"first": 0, "second": 1, "third": 2, "last": -1, "final": -1}

# A follow-up that names no task but points back at one ("the second one",
# "that one", "it"). The message is then about a single earlier task, so its
# own words about urgency apply to that task.
_REFERENTIAL_CUE = re.compile(
    r"\b(?:that\s+one|this\s+one|it|it's|its)\b",
    re.IGNORECASE,
)


def _contains_word(text: str, word: str) -> bool:
    return bool(re.search(rf"\b{re.escape(word)}\b", text, re.IGNORECASE))


def _has_task_noun(text: str) -> bool:
    """Whether the text names a deliverable of its own.

    "the final one" is an ordinal, not a final exam, so ordinals are taken
    out first.
    """

    text = _ORDINAL_FOLLOWUP.sub(" ", text)

    return any(_contains_word(text, noun) for noun in _TASK_NOUNS)


def _is_referential_followup(student_text: str) -> bool:
    """Whether the message points back at an earlier task instead of naming
    one: no task noun of its own, but a cue that says "that one"."""

    if _has_task_noun(student_text):
        return False

    return bool(
        _ORDINAL_FOLLOWUP.search(student_text)
        or _REFERENTIAL_CUE.search(student_text)
    )


def _task_kinds(title: str, category: str | None) -> set[str]:
    """The kind of task a proposal is, as task nouns: {"exam"} for
    "Algorithms exam", {"lab", "report"} for "Networks lab report".

    "final" counts only on its own, since in "Final Project" it describes
    the project.
    """

    kinds = set(re.findall(r"[a-z]+", title.lower())) & _TASK_NOUNS
    if category and category.lower() in _TASK_NOUNS:
        kinds.add(category.lower())

    return kinds - {"final"} or kinds


def explicit_priority(
    title: str,
    category: str | None,
    student_text: str,
    single_followup: bool = False,
    other_tasks: list[tuple[str, str | None]] | None = None,
) -> str:
    """"low", "high" or "medium" from the student's own words about this task.

    Only explicit wording counts ("urgent", "not urgent", ...), in the
    clauses that name the task, so neither a deadline nor the category makes
    a task high priority, and the model can't invent or drop a priority.

    `single_followup` is True only when this is the one task proposed for a
    message ("the second one is very important"). The message's own words
    then apply to it even though they don't name it. With several tasks
    there is no telling which one "it" means, so they stay medium.

    `other_tasks` are the other proposals for the same message, as
    (title, category). When given, a clause naming the task only by its
    kind ("the exam is very important") counts for it, as long as no other
    proposal is that kind of task too.
    """

    clauses = [c for c in _PRIORITY_CLAUSES.split(student_text) if c.strip()]
    words = set(re.findall(r"[a-z0-9]+", title.lower())) - _GENERIC_TITLE_WORDS

    # Use the category if the title has no identifying words.
    if not words:
        words = set(re.findall(r"[a-z]+", title.lower())) or {
            (category or "").lower()
        }

    def names(clause: str, candidates) -> bool:
        return any(
            re.search(r"\b" + re.escape(word) + r"\b", clause, re.IGNORECASE)
            for word in candidates if word
        )

    # Kinds of task only this proposal is, so "the exam" means it.
    own_kinds: set[str] = set()
    if other_tasks is not None:
        own_kinds = _task_kinds(title, category)
        for other_title, other_category in other_tasks:
            own_kinds -= _task_kinds(other_title, other_category)

    # A clause about this task, and one right after it that names no task
    # at all ("... project due Friday. It is urgent.").
    matching_clauses = []
    previous_matched = False
    for clause in clauses:
        if names(clause, words) or names(clause, own_kinds):
            matching_clauses.append(clause)
            previous_matched = True
        elif previous_matched and not names(clause, _TASK_NOUNS):
            matching_clauses.append(clause)
        else:
            previous_matched = False
    matching = " ".join(matching_clauses)

    if _LOW_PRIORITY.search(matching):
        return "low"
    if _HIGH_PRIORITY.search(matching):
        return "high"

    if (
        single_followup
        and not matching_clauses
        and _is_referential_followup(student_text)
    ):
        # "The second one is ... and it's very important": the message names
        # no deliverable, so its own words are about the task it points at.
        if _LOW_PRIORITY.search(student_text):
            return "low"
        if _HIGH_PRIORITY.search(student_text):
            return "high"

    return "medium"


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
        calendar=False,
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

                "Return a JSON object with exactly one top-level field: "
                "proposals.\n\n"

                "Each proposal must contain the following fields when known:\n"
                "- title: concise task title (required).\n"
                "- description: string or null.\n"
                "- course: course name or null.\n"
                "- category: Assignment, Exam, Project, Quiz, Presentation, Other, or null.\n"
                "- priority: low, medium, high, or null.\n"
                "- deadline_words: the student's own words for the deadline "
                "DAY, copied exactly from the message, or null.\n"
                "- time_words: the student's own words for the deadline TIME "
                "of day, copied exactly from the message, or null.\n"
                "Only title is required. Do not invent missing information.\n\n"

                "DEADLINE RULES:\n"
                "1. Copy the words exactly as the student wrote them, for "
                "example 'tomorrow', 'next Friday', 'Monday', 'in 3 days', "
                "'December 5'. Do not turn them into a date and do not "
                "calculate anything; the app does that.\n"
                "2. time_words only when the student wrote a time, for "
                "example '14:00' or '2pm'. Otherwise null.\n"
                "3. Never invent a deadline. No deadline in the message: "
                "deadline_words and time_words null.\n"
                "4. Words for one task's deadline must not be used for another "
                "task unless the message clearly connects them.\n\n"

                "EXAMPLES:\n"
                "- 'exam tomorrow' -> deadline_words 'tomorrow', time_words null\n"
                "- 'essay due Monday' -> deadline_words 'Monday', time_words null\n"
                "- 'lab report by Friday 14:00' -> deadline_words 'Friday', "
                "time_words '14:00'\n"
                "- 'report due December 5 at 23:00' -> deadline_words "
                "'December 5', time_words '23:00'\n"
                "- 'prepare my presentation' -> deadline_words null, "
                "time_words null\n"
                "- 'I have a Linear Algebra midterm and an Operating Systems "
                "presentation' -> TWO proposals, both with deadline_words "
                "null and time_words null (a listed task needs no deadline "
                "to be a task)\n\n"

                "FOLLOW-UPS:\n"
                "1. When the current message refers to a single earlier item "
                "('the second one', 'that one', 'it'), extract ONLY that one "
                "task. Never re-extract the other tasks from earlier turns.\n"
                "2. Use the earlier messages to know which task is meant "
                "(its title and category), but the deadline and the priority "
                "come from the current message only.\n\n"

                "PRIORITY RULES:\n"
                "1. Default to medium.\n"
                "2. Use high only when the student explicitly says urgent, "
                "very important, critical, or high priority.\n"
                "3. Use low only when the student explicitly says unimportant, "
                "low priority, or not urgent.\n"
                "4. Evaluate each task independently.\n\n"

                "If no identifiable academic tasks are present, return "
                "an empty proposals list.\n"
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
        response_format=ModelProposalResponse.model_json_schema(),
    )

    result = parse_proposal_response(
        raw_content,
        timezone_name=timezone_name,
        student_text=student_text,
        current_time_utc=current_time_utc,
    )

    # qwen2.5:3b leaves out a task without a deadline named next to one with
    # a deadline ("project by next Wednesday, and I have a History quiz").
    # Prompt changes only moved the misses around, so the parts of the
    # message that name a task no proposal covers are asked about once more,
    # on their own and without the history.
    missed = _missed_clauses(result.proposals, student_text)

    if not missed:
        return result

    missed_text = " ".join(missed)
    extra = parse_proposal_response(
        _ollama_chat(
            messages=[messages[0], {"role": "user", "content": missed_text}],
            response_format=ModelProposalResponse.model_json_schema(),
        ),
        timezone_name=timezone_name,
        student_text=student_text,
        current_time_utc=current_time_utc,
    )

    titles = {proposal.title.casefold() for proposal in result.proposals}
    added = [
        proposal
        for proposal in extra.proposals
        if proposal.title.casefold() not in titles
        and _clause_is_covered(missed_text, [proposal])
    ]

    return ProposalResponse(
        proposals=result.proposals + added,
        warnings=result.warnings
        + [
            warning
            for warning in extra.warnings
            if any(proposal.title in warning for proposal in added)
        ],
    )


def _identifying_words(title: str) -> set[str]:
    """The words of a title that say which task it is ("history" in
    "History quiz"), without the generic ones."""

    return set(re.findall(r"[a-z0-9]+", title.lower())) - _GENERIC_TITLE_WORDS


def _clause_is_covered(clause: str, proposals: list[TaskProposal]) -> bool:
    """Whether one of the proposals is the task this clause names.

    It is if one of a title's identifying words is in the clause, or if a
    proposal is the same kind of task (task noun or category): "the exam is
    very important" next to "Algorithms exam" is about that exam. Two tasks
    of one kind ("a Math quiz and a History quiz") therefore aren't
    rechecked.
    """

    clause_nouns = {n for n in _TASK_NOUNS if _contains_word(clause, n)}

    for proposal in proposals:
        if any(
            _contains_word(clause, word)
            for word in _identifying_words(proposal.title)
        ):
            return True

        nouns = set(re.findall(r"[a-z]+", proposal.title.lower()))
        nouns.add((proposal.category or "").lower())
        if nouns & clause_nouns:
            return True

    return False


def _missed_clauses(
    proposals: list[TaskProposal], student_text: str
) -> list[str]:
    """The clauses of the message that name a task no proposal covers.

    Only when the model proposed something: a message it found no task in
    ("how do I study for an exam?") isn't second-guessed.
    """

    if not proposals:
        return []

    return [
        # ", and I have a quiz" splits at the comma: drop the leading "and".
        _LEADING_CONJUNCTION.sub("", clause.strip())
        for clause in _PRIORITY_CLAUSES.split(student_text)
        if clause.strip()
        and any(_contains_word(clause, noun) for noun in _TASK_NOUNS)
        and not _clause_is_covered(clause, proposals)
    ]


_LEADING_CONJUNCTION = re.compile(
    r"^(?:and|but|also|while|whereas|plus)\s+", re.IGNORECASE
)


class ModelProposal(BaseModel):
    """What the model is asked to write. For the deadline it only copies the
    student's words; `app/agents/deadline_words.py` turns them into a date
    and the code builds `due_date` / `due_at` in the student's time zone."""

    title: str
    description: str | None = None
    course: str | None = None
    category: (
        Literal["Assignment", "Exam", "Project", "Quiz", "Presentation", "Other"]
        | None
    ) = None
    priority: Literal["low", "medium", "high"] | None = None
    deadline_words: str | None = None
    time_words: str | None = None


class ModelProposalResponse(BaseModel):
    """The model writes proposals only. Every warning the student sees is
    made here in code (an unreadable deadline or proposal): the model's own
    warnings were noise, such as "The other tasks are not specified in the
    message" next to a correct quiz proposal."""

    proposals: list[ModelProposal] = Field(default_factory=list)


UNREADABLE_RESPONSE_WARNING = (
    "The AI response could not be validated. Please try again."
)

_CATEGORY_SPELLING = {
    value.casefold(): value
    for value in (
        "Assignment", "Exam", "Project", "Quiz", "Presentation", "Other",
    )
}


def _normalise_proposal(
    proposal: dict,
    zone: ZoneInfo,
    today: date | None = None,
    student_text: str = "",
    check_clauses: bool = False,
) -> dict:
    """Fix spellings and deadline fields the model often gets slightly wrong.

    With `check_clauses` (chat messages, not documents) the deadline words
    are also checked against the clause about this task: see
    `_deadline_words_for_task`.

    The model's answer gives the deadline as the student's own words
    (`deadline_words`, `time_words`), which are turned into `due_date` or
    `due_at` here. The contract's fields (`due_date`, `due_at`, and a local
    `due_time`) are accepted too. Nothing is invented: a category or
    priority that can't be mapped becomes null (the backend then uses its
    defaults). The key `_deadline_warning` holds a warning about the
    deadline (with a `{title}` placeholder), or None.
    """

    proposal = dict(proposal)
    raw_time = proposal.pop("due_time", None)

    no_deadline_at_all = (
        raw_time is None
        and not proposal.get("due_date")
        and not proposal.get("due_at")
    )

    if (
        "deadline_words" in proposal
        or "time_words" in proposal
        or (check_clauses and no_deadline_at_all)
    ):
        # The current answer format: the student's own words. (With no
        # deadline field at all, a chat message is still read for one.)
        day_words = proposal.pop("deadline_words", None)
        time_words = proposal.pop("time_words", None)

        if check_clauses and student_text:
            day_words, time_words = _deadline_words_for_task(
                proposal.get("title"),
                proposal.get("category"),
                day_words,
                time_words,
                student_text,
            )

        due_date, due_at, warning = _deadline_from_words(
            day_words,
            time_words,
            today,
            student_text,
            zone,
        )
    else:
        due_date, due_at, warning = _deadline_from_fields(
            proposal.get("due_date"), proposal.get("due_at"), raw_time, zone
        )

    proposal["due_date"] = due_date
    proposal["due_at"] = due_at
    proposal["due_date_only"] = due_date is not None
    proposal["_deadline_warning"] = warning
    return _normalise_labels(proposal)


# A clause whose deadline may cover several tasks ("are both due Friday").
_SHARED_DEADLINE = re.compile(
    r"\b(?:both|all|each|they|them|are)\b", re.IGNORECASE
)

# A clause about starting work, not about a deadline ("I'll start the essay
# tomorrow").
_START_WORDS = re.compile(
    r"\b(?:start|starting|begin|beginning|work(?:ing)?\s+on)\b", re.IGNORECASE
)

_FULL_WEEKDAYS = (
    "monday|tuesday|wednesday|thursday|friday|saturday|sunday"
)
_MONTH_NAMES = "|".join(sorted(MONTHS, key=len, reverse=True))

# A clear day right after a deadline word: "for next Tuesday", "due on
# December 18", "is tomorrow". Only full weekday names ("sun" is a word).
_DAY_AFTER_CUE = re.compile(
    r"\b(?:due(?:\s+(?:on|by))?|by|on|for|before|until|till|is)\s+("
    r"today|tonight|tomorrow|"
    rf"(?:(?:this|next|coming)\s+)?(?:{_FULL_WEEKDAYS})|"
    rf"(?:{_MONTH_NAMES})\.?\s+\d{{1,2}}(?:st|nd|rd|th)?(?:,?\s+\d{{4}})?|"
    rf"\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{_MONTH_NAMES})(?:,?\s+\d{{4}})?"
    r")\b",
    re.IGNORECASE,
)


def _clauses(text: str) -> list[str]:
    return [c.strip() for c in _PRIORITY_CLAUSES.split(text) if c.strip()]


def _names_this_task(clause: str, title: str, category: str | None) -> bool:
    return any(
        _contains_word(clause, word)
        for word in _identifying_words(title) | _task_kinds(title, category)
    )


def _deadline_words_for_task(
    title, category, day_words, time_words, student_text: str
):
    """The deadline words checked against the clauses of the message.

    - Words found only in a clause about another task ("a Genetics exam,
      and the Robotics project is due on December 18") are not this task's
      deadline: dropped, with the time.
    - No words from the model, but the clause about this task has a clear
      day after a deadline word ("a Marketing presentation for next
      Tuesday"): those words are used. The day and time are then checked
      and resolved as usual.
    """

    if not isinstance(title, str) or not title.strip():
        return day_words, time_words

    clauses = _clauses(student_text)

    if isinstance(day_words, str) and day_words.strip():
        wanted = " ".join(day_words.split()).casefold()
        containing = [
            clause
            for clause in clauses
            if wanted in " ".join(clause.split()).casefold()
        ]

        if containing and all(
            _has_task_noun(clause)
            and not _names_this_task(clause, title, category)
            and not _SHARED_DEADLINE.search(clause)
            for clause in containing
        ):
            return None, None

        return day_words, time_words

    if time_words:
        return day_words, time_words

    for clause in clauses:
        if _names_this_task(clause, title, category) and not (
            _START_WORDS.search(clause)
        ):
            match = _DAY_AFTER_CUE.search(clause)
            if match:
                return match.group(1), None

    return day_words, time_words


def _deadline_from_words(
    deadline_words,
    time_words,
    today: date | None,
    student_text: str,
    zone: ZoneInfo,
) -> tuple[str | None, str | None, str | None]:
    """(due_date, due_at, warning) from the words the model copied.

    Words that aren't really in the student's message are ignored, so a
    deadline the model made up never reaches the student. A time without
    a date ("by 5pm") is today.
    """

    day_text = deadline_words if isinstance(deadline_words, str) else None
    time_text = time_words if isinstance(time_words, str) else None

    if day_text and time_text is None:
        day_text, time_text = split_date_and_time(day_text)

    warning = None
    if day_text and not appears_in(day_text, student_text):
        # Not the student's words: an invented or rewritten deadline.
        day_text, warning = None, DEADLINE_UNREADABLE
    if time_text and not appears_in(time_text, student_text):
        time_text = None
    if day_text and not time_text:
        # The model often leaves out a time it should have copied.
        time_text = time_after(day_text, student_text)

    if today is None or (not day_text and not time_text):
        return None, None, warning

    day = resolve_date(day_text, today) if day_text else today
    if day is None:
        return None, None, DEADLINE_UNREADABLE

    clock = resolve_time(time_text) if time_text else None
    if time_text and clock is None:
        if not day_text:
            return None, None, DEADLINE_UNREADABLE
        return day.isoformat(), None, TIME_UNREADABLE

    if clock is not None:
        # The exact instant, with the offset of that day (also across a
        # daylight saving time change).
        return None, datetime.combine(day, clock, tzinfo=zone).isoformat(), None
    return day.isoformat(), None, None


def _normalise_labels(proposal: dict) -> dict:
    """Category and priority spellings, and evidence (Sprint 4) cleared."""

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

    # Evidence is reserved for Sprint 4 documents.
    proposal["evidence"] = None
    return proposal


def _deadline_from_fields(
    raw_date, raw_at, raw_time, zone: ZoneInfo
) -> tuple[str | None, str | None, str | None]:
    """(due_date, due_at, warning) from the contract's own fields, with an
    optional local `due_time` for a date."""

    due_date, due_at, deadline_unreadable = _read_deadline(raw_date, raw_at)
    warning = DEADLINE_UNREADABLE if deadline_unreadable else None

    time_text = raw_time.strip() if isinstance(raw_time, str) else ""
    if time_text:
        local_time = _as_local_time(time_text)
        if due_date is not None and local_time is not None:
            # The exact instant, with the offset of that day (also across
            # a daylight saving time change).
            due_at = datetime.combine(
                date.fromisoformat(due_date), local_time, tzinfo=zone
            ).isoformat()
            due_date = None
        elif due_date is not None:
            warning = TIME_UNREADABLE
        elif due_at is None:
            # A time without a date can't be placed.
            warning = DEADLINE_UNREADABLE

    return due_date, due_at, warning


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


_LOCAL_TIME = re.compile(r"([01]?\d|2[0-3]):([0-5]\d)(?::[0-5]\d)?")


def _as_local_time(value: str) -> time | None:
    """`value` as a wall-clock time ("14:00", "9:30"), or None."""

    match = _LOCAL_TIME.fullmatch(value)
    if match is None:
        return None
    return time(int(match.group(1)), int(match.group(2)))


# The first wording is the backend's own for a deadline it can't read.
DEADLINE_UNREADABLE = (
    "The deadline of “{title}” couldn't be read, so it has none. Please add it."
)
TIME_UNREADABLE = (
    "The time of “{title}”'s deadline couldn't be read, so it's due at the "
    "end of the day. Please check it."
)


# One entry per item in the model's answer, in its order: the proposal, or
# None when it couldn't be read, and its deadline warning, if any.
_Entry = tuple[TaskProposal | None, str | None]


def _filter_ordinal_followup(
    entries: list[_Entry], student_text: str
) -> list[_Entry]:
    """Keep only the one task an ordinal follow-up points at.

    A model that answers "the second one is due Monday" by re-listing both
    earlier tasks is right about which task is meant, so the extra ones are
    dropped here rather than shown to the student twice. Only a message that
    names no deliverable of its own counts, so "I have a project, the second
    one is urgent" keeps both.

    The ordinal counts the model's items as listed, unreadable ones
    included, so a dropped item doesn't shift "the second one" onto the
    third. An ordinal past the end of the list ("the third one" with two
    tasks) can't be matched, so everything is kept.
    """

    if len(entries) <= 1 or _has_task_noun(student_text):
        return entries

    match = _ORDINAL_FOLLOWUP.search(student_text)

    if match is None:
        return entries

    index = _ORDINALS[match.group(1).casefold()]

    if index >= len(entries):
        return entries

    return [entries[index]]


def parse_proposal_response(
    raw_content: str,
    timezone_name: str = "UTC",
    student_text: str = "",
    current_time_utc: str | None = None,
) -> ProposalResponse:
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

    if not isinstance(raw_proposals, list):
        logger.warning("Task proposal response could not be validated.")
        return ProposalResponse(warnings=[UNREADABLE_RESPONSE_WARNING])

    zone = ZoneInfo(timezone_name)
    today = (
        _local_now(timezone_name, current_time_utc).date()
        if current_time_utc
        else None
    )
    entries: list[_Entry] = []

    for item in raw_proposals:
        if not isinstance(item, dict):
            entries.append((None, None))
            continue

        normalised = _normalise_proposal(
            item, zone, today, student_text, check_clauses=True
        )
        deadline_warning = normalised.pop("_deadline_warning")

        try:
            proposal = TaskProposal.model_validate(normalised)
        except ValidationError:
            entries.append((None, None))
            continue

        entries.append((proposal, deadline_warning))

    # A follow-up that points at one earlier task is answered with that one,
    # even when the model re-listed the rest. Done before the priorities and
    # warnings, so neither is about a task that isn't proposed.
    entries = _filter_ordinal_followup(entries, student_text)

    proposals = [proposal for proposal, _ in entries if proposal is not None]
    unreadable = len(entries) - len(proposals)

    if student_text:
        # Only the student's explicit words set a priority. A message that
        # only points back ("it's urgent") sets it only for a lone task.
        single = len(proposals) == 1
        for proposal in proposals:
            proposal.priority = explicit_priority(
                proposal.title,
                proposal.category,
                student_text,
                single_followup=single,
                other_tasks=[
                    (other.title, other.category)
                    for other in proposals
                    if other is not proposal
                ],
            )

    # A "warnings" list the model may still write is ignored (see
    # ModelProposalResponse).
    warnings = [
        warning.format(title=proposal.title)
        for proposal, warning in entries
        if proposal is not None and warning
    ]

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
