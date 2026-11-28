import re
from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.chat_history import prepare_history
from app.errors import MCPUnavailableError
from app.mcp.client import list_student_tasks, validate_task_list


@dataclass
class ChatIntents:
    retrieve_tasks: bool = False
    extract_tasks: bool = False
    # Asks to change, complete or delete an existing task. The AI can't do
    # that (AI permissions, issue #9): the reply says where the student does
    # it in the app, and no new task is proposed from such a message.
    change_tasks: bool = False
    # Asks which open tasks to work on first ("help me plan my week"): the
    # Task Agent hands the open tasks to the Planning Agent (workflow.py).
    plan_study: bool = False


# Planning requests. Only explicit ones: "I need to plan my presentation"
# is still a task to do, not a request for a study plan.
_PLAN_OBJECT = (
    r"(?:my|the|this|next|a|out\s+my|out\s+the)\s+"
    r"(?:week|weekend|days|study|studying|studies|revision|time|schedule|"
    r"tasks|exams|assignments|work|workload|semester)\b"
)
_PLAN_REQUEST = re.compile(
    r"\bstudy\s+(?:plan|schedule)\b"
    r"|\bplan\s+" + _PLAN_OBJECT +
    r"|\b(?:organi[sz]e|prioriti[sz]e|order|schedule)\s+" + _PLAN_OBJECT +
    r"|\bhelp\s+me\s+(?:plan|prioriti[sz]e|organi[sz]e)\b"
    r"|\bwhat\s+should\s+i\s+(?:work\s+on|study|do|start\s+with|focus\s+on)"
    r"\s+(?:first|next|now)\b"
    r"|\bwhere\s+should\s+i\s+start\b"
    r"|\bwhich\s+(?:task|one)\s+should\s+i\s+(?:do|start|work\s+on)\b"
)


def asks_to_plan_study(text: str) -> bool:
    """Whether the text asks for a suggested order of the open tasks.

    "Help me plan my week", "make me a study plan", "what should I work on
    first?". Not "I need to plan my presentation due Friday" (a task).
    """

    return _PLAN_REQUEST.search(_normalise(text)) is not None


CHANGE_TASKS_REPLY = (
    "I can't change, complete or delete tasks myself. Open the task in the "
    "Tasks tab: there you can edit it, mark it as done or delete it."
)

# Always about an existing task when they name one ("delete my essay").
_TASK_NOUN_PATTERN = (
    r"(?:task|tasks|assignment|assignments|exam|exams|midterm|final|quiz|"
    r"project|presentation|homework|essay|report|lab|thesis|paper)"
)
# The task is the verb's object: "delete my physics exam", "move the quiz",
# "cancel it" is not enough. Up to three words in between ("my physics lab
# report"), but no preposition, so "delete old files for my lab" is no
# request about the lab.
_OBJECT = (
    r"\s+(?:(?:my|the|this|that|these|those|all)\s+)?"
    r"(?:(?!for\b|from\b|in\b|of\b|with\b|on\b|to\b|about\b)[a-z0-9']+\s+){0,3}?"
    + _TASK_NOUN_PATTERN + r"\b"
)
_CHANGE_TASK = re.compile(
    r"\b(?:delete|remove|cancel|erase|rename|reschedule|postpone|move|push|"
    r"complete|finish)" + _OBJECT
)
_MARK_DONE = re.compile(
    r"\bmark\s+(?:it|this|that|(?:my|the|this|that)\s+[a-z0-9' ]{1,40}?)\s+as\s+"
    r"(?:done|complete|completed|finished)\b"
)
# "Change the deadline/priority of my report", "update my task".
_EDIT_FIELD = re.compile(
    r"\b(?:change|update|edit|set|extend|move|push)\s+(?:my|the|its|this|that)\s+"
    r"(?:deadline|due date|priority|category|task|tasks)\b"
)


def asks_to_change_tasks(message: str) -> bool:
    """Whether the message asks to change, complete or delete a task.

    "Delete my physics exam", "move my exam to Friday", "mark the essay as
    done", "change the deadline of my report". Not "how do I remove
    duplicates in SQL" (no task), "I finished my essay" (a statement) or
    "I have to delete old files for my lab" (the files, not the lab).
    """

    text = _normalise(message)

    # "I need to finish my report" is work to do, not a request to tick it off.
    if re.search(r"\b(?:need|have|has|must|got)\s+to\s+(?:complete|finish)\b", text):
        text = re.sub(r"\b(?:complete|finish)\b", " ", text)

    return bool(
        _CHANGE_TASK.search(text)
        or _MARK_DONE.search(text)
        or _EDIT_FIELD.search(text)
    )


# Requests about tasks that already exist. These are answered from MCP, not
# by asking the model to extract new tasks.
TASK_QUERY_PHRASES = (
    "my tasks",
    "what tasks",
    "list tasks",
    "show tasks",
    "unfinished tasks",
    "pending tasks",
    "upcoming deadlines",
    "what is due",
    "what's due",
    "what do i have",
    "what other tasks do i have",
    "my assignments",
    "my exams",
)

# Deliverables a student actually has to produce, prepare for, or sit. Only
# these count as a task. Academic context — a subject, a professor, lectures,
# studying, a general interest — is deliberately absent from this set: naming
# it is not a request to extract a task.
TASK_NOUNS = frozenset(
    {
        "assignment",
        "assignments",
        "exam",
        "exams",
        "examination",
        "midterm",
        "midterms",
        "final",
        "finals",
        "quiz",
        "quizzes",
        "project",
        "projects",
        "presentation",
        "presentations",
        "homework",
        "essay",
        "essays",
        "report",
        "reports",
        "lab",
        "labs",
        "laboratory",
        "thesis",
        "coursework",
        "submission",
        "paper",
        "papers",
        "reading",
        "note",
        "notes",
    }
)

# Work the student still has to do, rather than work already finished.
WORK_VERBS = frozenset(
    {
        "finish",
        "submit",
        "write",
        "complete",
        "prepare",
        "start",
        "begin",
        "review",
        "revise",
        "work",
        "do",
        "hand",
        "plan",
        "study",
    }
)

# When the work is anchored, for example "next week" or "due Friday".
TIME_MARKERS = frozenset(
    {
        "today",
        "tomorrow",
        "tonight",
        "week",
        "weekend",
        "month",
        "monday",
        "tuesday",
        "wednesday",
        "thursday",
        "friday",
        "saturday",
        "sunday",
        "due",
        "deadline",
        "urgent",
        "upcoming",
        "soon",
        "later",
    }
)

# "I have an exam", "I need to finish it": the student owns outstanding work.
OWNERSHIP_SIGNALS = frozenset(
    {
        "have",
        "has",
        "got",
        "need",
        "needs",
        "must",
    }
)

# Work still open even though it is not finished yet.
OUTSTANDING_MARKERS = frozenset(
    {
        "yet",
        "still",
        "left",
    }
)

# Statements about work that is already done describe the past, not a task.
# Only past-tense verbs: a bare past time word such as "yesterday" is not
# enough, because "I have a report due yesterday" is still outstanding work.
COMPLETED_WORK_MARKERS = frozenset(
    {
        "finished",
        "done",
        "completed",
        "submitted",
        "handed",
        "turned",
        "graded",
        "attended",
        "passed",
        "took",
        "wrote",
        "written",
        "sent",
    }
)

# A question about existing work ("When is my exam?") is not a new task.
QUESTION_STARTERS = frozenset(
    {
        "what",
        "when",
        "where",
        "which",
        "who",
        "whom",
        "whose",
        "why",
        "how",
        "do",
        "does",
        "did",
        "is",
        "are",
        "was",
        "were",
        "can",
        "could",
        "should",
        "would",
        "will",
        "have",
        "has",
        "am",
    }
)

# A question that explicitly asks to add/remember something is still a task
# request, for example "Can you add my exam to the list?".
CREATION_CUES = (
    "add",
    "create",
    "remind",
    "remember",
    "don't forget",
    "do not forget",
    "put on my list",
    "schedule",
)

# A follow-up such as "the second one is due Friday" only makes sense with
# earlier academic context; the history check below supplies that context.
FOLLOW_UP_CUES = (
    "the first one",
    "the second one",
    "the third one",
    "that one",
    "this one",
    "the same",
    "another one",
    "also due",
    "it's due",
    "it is due",
    "its due",
)

CLAUSE_SPLITTER = re.compile(
    r"(?<=[.!?])\s+|\s*,\s*|\s+(?:and|but|also|then|while|whereas)\s+",
    re.IGNORECASE,
)


def _normalise(text: str) -> str:
    return " ".join(text.casefold().split())


def _clauses(text: str) -> list[str]:
    return [
        clause.strip()
        for clause in CLAUSE_SPLITTER.split(text)
        if clause.strip()
    ]


def _without_task_query_phrases(text: str) -> str:
    """Remove retrieval wording so its nouns do not look like a new task."""

    for phrase in sorted(TASK_QUERY_PHRASES, key=len, reverse=True):
        text = text.replace(phrase, " ")

    return text


def _contains_word(text: str, word: str) -> bool:
    return re.search(rf"\b{re.escape(word)}\b", text) is not None


def _contains_any_word(text: str, words) -> bool:
    return any(
        _contains_word(text, word)
        for word in words
    )


def _contains_phrase(text: str, phrase: str) -> bool:
    if " " in phrase:
        return phrase in text

    return _contains_word(text, phrase)


def _contains_task_noun(text: str) -> bool:
    """Whether the text names a deliverable, not just academic context."""

    return _contains_any_word(text, TASK_NOUNS)


def _has_creation_cue(text: str) -> bool:
    return any(
        _contains_phrase(text, cue)
        for cue in CREATION_CUES
    )


def _has_work_signal(text: str) -> bool:
    """Something the student still has to do, or when it has to be done by."""

    return (
        _contains_any_word(text, WORK_VERBS)
        or _contains_any_word(text, TIME_MARKERS)
        or _contains_any_word(text, OWNERSHIP_SIGNALS)
        or _contains_any_word(text, OUTSTANDING_MARKERS)
    )


def _has_completed_work(text: str) -> bool:
    """Work described as already done: past tense, not a new task."""

    if "n't" in text or " not " in text or " yet" in text:
        return False

    return _contains_any_word(text, COMPLETED_WORK_MARKERS)


# A clause cut off its subject by the splitter ("I also | have a quiz on
# Friday", "I study and | have an exam") starts like a question but is a
# statement. "Have I got any exams?" names a subject after the verb.
# "Have a look at my essay" is a request, not a task the student has.
_SUBJECTLESS_STATEMENT = re.compile(
    r"(?:have|has)\s+(?:a|an|to|got|another|some|two|three|several)\b"
    r"(?!\s+(?:look|go|try|chance|think)\b)"
)


def _is_question(clause: str) -> bool:
    clause = clause.strip()

    if clause.endswith("?"):
        return True

    if _SUBJECTLESS_STATEMENT.match(clause):
        return False

    first_word = re.match(r"[a-z']+", clause)

    return bool(
        first_word and first_word.group(0) in QUESTION_STARTERS
    )


def _clause_describes_task(clause: str) -> bool:
    """Whether a clause asks for a new task proposal.

    True for a deliverable the student still has to do, and for an explicit
    "add this" request. False for academic context, work already finished,
    and questions about tasks that already exist.
    """

    clause = _without_task_query_phrases(_normalise(clause))

    # "Can you add my exam to the list?" — explicit, even though a question.
    if _contains_task_noun(clause) and _has_creation_cue(clause):
        return True

    if _is_question(clause):
        return False

    if _has_completed_work(clause):
        return False

    return _contains_task_noun(clause) and _has_work_signal(clause)


def _history_names_a_deliverable(history) -> bool:
    """Whether an earlier user turn named a deliverable.

    Only user turns are considered: an assistant task list mentions task
    titles too, but it is not evidence that the current message adds a task.
    Only a deliverable counts, so academic context such as "I study computer
    science" must not make a follow-up such as "the second one is due Friday"
    trigger extraction.
    """

    for message in prepare_history(history):
        if message["role"] != "user":
            continue

        text = _without_task_query_phrases(
            _normalise(message["content"])
        )

        if _contains_task_noun(text):
            return True

    return False


def detect_chat_intents(message: str, history=None) -> ChatIntents:
    """Detect whether a chat message asks for tasks or describes a new one."""

    text = _normalise(message)

    retrieve_tasks = any(
        phrase in text for phrase in TASK_QUERY_PHRASES
    )

    plan_study = asks_to_plan_study(text)

    # "Help me plan my study for the exams" asks for advice, not for a new
    # exam; another clause ("I have a quiz on Friday") still adds one.
    extract_tasks = any(
        _clause_describes_task(clause)
        for clause in _clauses(text)
        if not asks_to_plan_study(clause)
    )

    if not extract_tasks and history:
        # Only a statement, not a question, can extend an earlier task.
        follow_up = any(
            not _is_question(clause)
            and any(cue in clause for cue in FOLLOW_UP_CUES)
            for clause in _clauses(text)
        )

        if follow_up:
            extract_tasks = _history_names_a_deliverable(history)

    change_tasks = asks_to_change_tasks(message)

    if change_tasks:
        # "Move my exam to Friday" is not a new exam.
        extract_tasks = False

    return ChatIntents(
        retrieve_tasks=retrieve_tasks,
        extract_tasks=extract_tasks,
        change_tasks=change_tasks,
        plan_study=plan_study,
    )


async def retrieve_tasks_if_needed(
    message: str,
    student_id: str,
    timezone: str = "UTC",
    history=None,
    intents: ChatIntents | None = None,
) -> dict:
    """Retrieve existing tasks only when the message requests them."""

    intents = intents or detect_chat_intents(message, history=history)

    if not intents.retrieve_tasks:
        return {}

    tasks_data = await list_student_tasks(
        student_id=student_id,
        timezone=timezone,
    )

    if asks_for_open_tasks(message):
        tasks_data = _without_done_tasks(validate_task_list(tasks_data))

    return tasks_data


# "Unfinished tasks", "what is due": the student wants work still to do.
OPEN_TASK_PHRASES = (
    "unfinished",
    "pending",
    "open tasks",
    "not done",
    "still to do",
    "what is due",
    "what's due",
    "upcoming deadlines",
)


def asks_for_open_tasks(message: str) -> bool:
    text = _normalise(message)
    return any(phrase in text for phrase in OPEN_TASK_PHRASES)


def _without_done_tasks(tasks_data: dict) -> dict:
    """Leave out done tasks. Their number is only known exactly when the
    backend sent every task; otherwise `total` stays the backend's count of
    all tasks and `checked` says how many were looked at."""

    tasks = tasks_data["tasks"]
    open_tasks = [task for task in tasks if task.get("status") != "done"]
    complete = len(tasks) >= tasks_data["total"]

    return {
        "tasks": open_tasks,
        "total": len(open_tasks) if complete else tasks_data["total"],
        "open_only": True,
        "checked": len(tasks),
    }


def _zone(timezone: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(timezone or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def format_task_list(tasks_data: dict, timezone: str = "UTC") -> str:
    """Format retrieved tasks into a readable chat response.

    The response is validated first, so an unreadable MCP answer raises
    instead of being shown as "you have no tasks". Times are shown in the
    student's time zone, like everywhere else in the app.
    """

    tasks_data = validate_task_list(tasks_data)

    tasks = tasks_data["tasks"]
    total = tasks_data["total"]
    open_only = tasks_data.get("open_only", False)
    zone = _zone(timezone)
    zone_label = " UTC" if zone.key == "UTC" else ""

    if not tasks:
        if open_only:
            return "You have no unfinished tasks."
        return "You currently have no tasks."

    kind = "unfinished task(s)" if open_only else "task(s)"

    if total > len(tasks) and not open_only:
        lines = [f"You have {total} {kind}. The first {len(tasks)}:"]
    elif total > tasks_data.get("checked", total):
        lines = [
            f"Your {kind} (only your first "
            f"{tasks_data['checked']} tasks were checked):"
        ]
    else:
        lines = [f"You have {len(tasks)} {kind}:"]

    for task in tasks:
        # One line per task, even if a title contains line breaks.
        title = " ".join(task["title"].split())
        category = task.get("category", "Other")
        status = task.get("status", "unknown")
        priority = task.get("priority", "medium")

        line = (
            f"- {title} ({category}, {status}, "
            f"{priority} priority)"
        )

        try:
            if task.get("due_date_only") and task.get("due_date"):
                due_date = date.fromisoformat(task["due_date"])
                line += f" — Due {due_date.strftime('%b %d, %Y')}"

            elif task.get("due_at"):
                due_at = datetime.fromisoformat(
                    task["due_at"].replace("Z", "+00:00")
                ).astimezone(zone)
                line += (
                    f" — Due {due_at.strftime('%b %d, %Y %H:%M')}{zone_label}"
                )

            else:
                line += " — No deadline"
        except (AttributeError, TypeError, ValueError) as error:
            # A malformed deadline is a bad upstream answer, not "no tasks".
            raise MCPUnavailableError() from error

        lines.append(line)

    return "\n".join(lines)
