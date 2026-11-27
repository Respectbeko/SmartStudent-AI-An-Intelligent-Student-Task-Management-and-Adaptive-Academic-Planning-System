"""The backend's client for the AI service (Person Z).

Interface agreed on issue #9 (2026-11-25):

    POST {AI_SERVICE_URL}/internal/v1/extract-tasks
    X-Internal-API-Key: <INTERNAL_API_KEY>, X-Student-ID, X-Timezone
    {"student_id", "message", "timezone", "current_time_utc"}
    → 200 {"proposals": [{"title", "due_date_only", "due_date", "due_at",
                          "priority", "category", "description", "course",
                          "evidence", "source_document_id"}],
           "warnings": ["…"]}

    POST {AI_SERVICE_URL}/internal/v1/chat           (same headers)
    {"student_id", "conversation_id", "message", "history": [{"role", "content"}],
     "document_ids", "timezone", "current_time_utc"}
    → 200 {"content", "proposals": [same fields], "citations", "warnings"}

    POST {AI_SERVICE_URL}/internal/v1/plan-advice    (same headers; contract v0.5,
    decision 7, proposed to Person Z on issue #9 section D, not agreed yet)
    {"student_id", "timezone", "current_time_utc", "start_date", "end_date",
     "daily_study_minutes", "free_times": [{"day", "start_time", "end_time"}],
     "tasks": [{"id", "title", "course", "category", "priority", "status",
                "due_at", "due_date_only", "due_date", "estimated_minutes"}]}
    → 200 {"summary": "…" | null,
           "tasks": [{"task_id", "minutes": 120 | null, "rationale": "…" | null}]}
    The order of "tasks" is the suggested order; "minutes" is used only for
    tasks without the student's own estimated_minutes. It is only advice: the
    backend's scheduler (app/planner.py) places the sessions and enforces the
    rules, and plans without it when this call fails.

Documents (Sprint 4, contract "Backend decisions (Sprint 4)", proposed to Person Z
as open question 6; his design docs on `main` follow them):

    POST {AI_SERVICE_URL}/internal/v1/documents      (same headers; multipart:
    file, document_id, filename, content_type)
    → 200 {"page_count": 12 | null, "warnings": []}
    → 422 {"error_message": "…"} for a file it can't read (shown to the student)

    DELETE {AI_SERVICE_URL}/internal/v1/documents/{document_id}
    → 204 (also for an id it doesn't know)

    POST {AI_SERVICE_URL}/internal/v1/ask             (same headers)
    {"student_id", "question", "document_ids", "timezone", "current_time_utc"}
    → 200 {"status": "answered" | "insufficient_evidence", "answer",
           "citations": [{"document_id", "page", "location", "excerpt"}], "warnings"}

    `chat` sends `document_ids` as an explicit list of the student's ready
    documents, never null; `extract-tasks` takes `document_id` instead of
    `message` for a document (the AI service reads its own chunks).

Citations are untrusted too (decisions 7 and 11): one outside the documents
sent is dropped, `document_name` comes from the backend's database, `page`
must be within 1 and the document's `page_count`, `excerpt` and `location`
are cut to 500 and 200 characters, and web sources are dropped until their
shape is agreed.

The AI service passes X-Student-ID and X-Timezone on to the backend's MCP tools,
so the model never chooses whose data it reads.

The AI's output is treated as untrusted input: every field is checked and
normalized here (lower-case enums, dates, lengths), so nothing the model
writes can break the API contract or the database. Any failure of the service
(down, slow, an error, an unreadable answer) becomes an `AIServiceError`,
which the routers return as `503` with a student-readable `detail`.
"""

import logging
import re
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Annotated, Any, TypeVar
from zoneinfo import ZoneInfo

import httpx2
from fastapi import Depends, Request
from pydantic import BaseModel, ConfigDict, ValidationError

from app.config import Settings
from app.deadlines import Deadline, DeadlineError, end_of_day, to_utc
from app.models import ESTIMATED_MINUTES_MAX, ESTIMATED_MINUTES_MIN, TaskCategory, TaskPriority
from app.planner import PlanAdvice, TaskAdvice
from app.schemas.common import COURSE_MAX, DESCRIPTION_MAX, TITLE_MAX

logger = logging.getLogger(__name__)

EXTRACT_PATH = "/internal/v1/extract-tasks"
CHAT_PATH = "/internal/v1/chat"
PLAN_ADVICE_PATH = "/internal/v1/plan-advice"
DOCUMENTS_PATH = "/internal/v1/documents"
ASK_PATH = "/internal/v1/ask"
RATIONALE_MAX = 300
SUMMARY_MAX = 1000
# A reply longer than this is cut (the app shows plain text).
REPLY_MAX = 20_000

AI_UNAVAILABLE = "The AI assistant isn't available right now. Please try again in a moment."

# Caps on what one answer may add; the confirm endpoint takes at most 50 too.
MAX_PROPOSALS = 50
MAX_WARNINGS = 10
WARNING_MAX = 300
EVIDENCE_MAX = 2000
# Citations (contract "Backend decisions (Sprint 4)", 7).
MAX_CITATIONS = 20
EXCERPT_MAX = 500
LOCATION_MAX = 200
DOCUMENT_ERROR_MAX = 300

E = TypeVar("E", TaskPriority, TaskCategory)

_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


class AIServiceError(Exception):
    """The AI service couldn't be used. `str(error)` is safe to show to the student."""

    def __init__(self, reason: str) -> None:
        super().__init__(AI_UNAVAILABLE)
        self.reason = reason  # for the logs only


@dataclass(frozen=True)
class ExtractedTask:
    title: str
    description: str | None
    course: str | None
    deadline: Deadline
    priority: TaskPriority
    category: TaskCategory
    evidence: str | None


@dataclass(frozen=True)
class Extraction:
    tasks: list[ExtractedTask]
    warnings: list[str]


@dataclass(frozen=True)
class ChatTurn:
    """One earlier message of the conversation, sent as history."""

    role: str  # "user" | "assistant"
    content: str


@dataclass(frozen=True)
class SourceDocument:
    """A document the AI may use, as the backend knows it. `page_count` is the
    highest page a citation may name: null for anything but a PDF, since a
    citation's `page` is for PDFs only (DOCX uses `location`)."""

    id: uuid.UUID
    name: str
    page_count: int | None


@dataclass(frozen=True)
class Citation:
    document_id: uuid.UUID
    document_name: str
    page: int | None
    location: str | None
    excerpt: str


@dataclass(frozen=True)
class ChatAnswer:
    content: str
    tasks: list[ExtractedTask]
    warnings: list[str]
    citations: list[Citation] = field(default_factory=list)


ANSWERED = "answered"
INSUFFICIENT_EVIDENCE = "insufficient_evidence"


@dataclass(frozen=True)
class Answer:
    """`assistant/ask`. `answer` is None and `citations` empty unless answered."""

    status: str
    answer: str | None
    citations: list[Citation]


NO_EVIDENCE = Answer(status=INSUFFICIENT_EVIDENCE, answer=None, citations=[])


@dataclass(frozen=True)
class Ingested:
    """The AI service's answer to a processed document."""

    page_count: int | None
    warnings: list[str]


class DocumentRejected(Exception):
    """The AI service can't read the file. `str(error)` is safe to show to the student."""


class _AIProposal(BaseModel):
    """One proposal as the AI sends it. Lenient on purpose: values are checked
    and normalized afterwards, and unknown fields are ignored."""

    model_config = ConfigDict(extra="ignore")

    title: str | None = None
    description: str | None = None
    course: str | None = None
    due_at: str | None = None
    due_date_only: bool | None = None
    due_date: str | None = None
    priority: str | None = None
    category: str | None = None
    evidence: str | None = None


def _text(value: str | None, limit: int, *, one_line: bool = False) -> str | None:
    """Trimmed and cut to `limit`; blank becomes None. `one_line` also joins
    lines and repeated spaces (titles, courses, warnings)."""
    if value is None:
        return None
    value = " ".join(value.split()) if one_line else value.strip()
    return value[:limit].strip() or None


def _enum(kind: type[E], value: str | None, default: E) -> E:
    # The AI service may use other spellings ("Assignment"); the API uses the
    # contract's lower-case values (Conventions → Enums).
    if value:
        try:
            return kind(value.strip().lower())
        except ValueError:
            pass
    return default


def _parse_date(value: str | None) -> date | None:
    if value is None or not _ISO_DATE.fullmatch(value.strip()):
        return None
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        return None


def _parse_instant(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        instant = datetime.fromisoformat(value.strip())
    except ValueError:
        return None
    # A time without an offset is never guessed (contract, Timestamps).
    return instant if instant.tzinfo is not None else None


def _deadline(proposal: _AIProposal, zone: ZoneInfo) -> tuple[Deadline, bool]:
    try:
        return _read_deadline(proposal, zone)
    except (DeadlineError, OverflowError):  # a date out of range counts as unreadable
        return Deadline.none(), True


def _read_deadline(proposal: _AIProposal, zone: ZoneInfo) -> tuple[Deadline, bool]:
    """The proposal's deadline, and whether a deadline it sent couldn't be read.

    A date wins (date only, 23:59 in the student's zone); otherwise an instant
    with an offset. Anything else is no deadline: the AI must never invent one.
    """
    day = _parse_date(proposal.due_date)
    if day is None and proposal.due_date_only:
        instant = _parse_instant(proposal.due_at)
        day = to_utc(instant).astimezone(zone).date() if instant else None
    if day is not None:
        return Deadline(due_at=end_of_day(day, zone), due_date_only=True, due_date=day), False

    instant = _parse_instant(proposal.due_at)
    if instant is not None:
        return Deadline(to_utc(instant), due_date_only=False, due_date=None), False

    sent_something = bool((proposal.due_date or "").strip() or (proposal.due_at or "").strip())
    return Deadline.none(), sent_something


def parse_extraction(body: Any, zone: ZoneInfo) -> Extraction:
    """Checks and normalizes the AI's answer. Raises AIServiceError if its shape is wrong."""
    if not isinstance(body, dict):
        raise AIServiceError("answer is not an object")
    return _parse_proposals(body, zone)


def parse_chat_answer(
    body: Any, zone: ZoneInfo, documents: list[SourceDocument] | None = None
) -> ChatAnswer:
    """The chat answer: text plus proposals checked exactly like extract-tasks,
    and citations checked against `documents` (the ones sent). The contract's
    ChatMessage has no warnings, so they are only logged.
    """
    if not isinstance(body, dict):
        raise AIServiceError("answer is not an object")
    content = body.get("content")
    if content is None:
        content = ""
    if not isinstance(content, str):
        raise AIServiceError("content is not a string")
    extraction = _parse_proposals(body, zone)
    return ChatAnswer(
        content=content.strip()[:REPLY_MAX].strip(),
        tasks=extraction.tasks,
        warnings=extraction.warnings,
        citations=clean_citations(body.get("citations"), documents or []),
    )


def _page(value: Any, page_count: int | None) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    if page_count is None or not 1 <= value <= page_count:
        return None
    return value


def clean_citations(raw: Any, documents: list[SourceDocument]) -> list[Citation]:
    """The citations that point to one of `documents`, checked and cut
    (decisions 7 and 11). Anything else is dropped, never an error."""
    if not isinstance(raw, list):
        return []
    known = {document.id: document for document in documents}
    citations: list[Citation] = []
    seen: set[tuple[object, ...]] = set()
    for item in raw:
        if not isinstance(item, dict):
            continue
        # Web sources wait until their shape is agreed (open question 1).
        if item.get("source", "document") not in (None, "document"):
            continue
        try:
            document_id = uuid.UUID(str(item.get("document_id", "")).strip())
        except ValueError:
            continue
        document = known.get(document_id)
        if document is None:
            continue
        excerpt = item.get("excerpt")
        excerpt = _text(excerpt, EXCERPT_MAX) if isinstance(excerpt, str) else None
        if excerpt is None:
            continue
        location = item.get("location")
        location = _text(location, LOCATION_MAX, one_line=True) if isinstance(location, str) else None
        citation = Citation(
            document_id=document.id,
            document_name=document.name,
            page=_page(item.get("page"), document.page_count),
            location=location,
            excerpt=excerpt,
        )
        key = (citation.document_id, citation.page, citation.location, citation.excerpt)
        if key in seen:
            continue
        seen.add(key)
        citations.append(citation)
        if len(citations) == MAX_CITATIONS:
            break
    return citations


def parse_answer(body: Any, documents: list[SourceDocument]) -> Answer:
    """The `ask` answer. An `answered` reply without text or without a valid
    citation left becomes `insufficient_evidence` (decision 8). Raises
    AIServiceError for an unusable answer."""
    if not isinstance(body, dict):
        raise AIServiceError("answer is not an object")
    status = body.get("status")
    if status == INSUFFICIENT_EVIDENCE:
        return NO_EVIDENCE
    if status != ANSWERED:
        raise AIServiceError("unknown answer status")
    answer = body.get("answer")
    answer = _text(answer, REPLY_MAX) if isinstance(answer, str) else None
    citations = clean_citations(body.get("citations"), documents)
    if answer is None or not citations:
        return NO_EVIDENCE
    return Answer(status=ANSWERED, answer=answer, citations=citations)


def parse_ingested(body: Any) -> Ingested:
    if not isinstance(body, dict):
        raise AIServiceError("answer is not an object")
    page_count = body.get("page_count")
    if isinstance(page_count, bool) or not isinstance(page_count, int) or page_count < 1:
        page_count = None
    raw_warnings = body.get("warnings")
    warnings = (
        [w for item in raw_warnings if isinstance(item, str) and (w := _text(item, WARNING_MAX, one_line=True))]
        if isinstance(raw_warnings, list)
        else []
    )
    return Ingested(page_count=page_count, warnings=warnings[:MAX_WARNINGS])


def _rejection_message(response: "httpx2.Response") -> str | None:
    try:
        body = response.json()
    except ValueError:
        return None
    message = body.get("error_message") if isinstance(body, dict) else None
    return _text(message, DOCUMENT_ERROR_MAX, one_line=True) if isinstance(message, str) else None


def _parse_proposals(body: dict[str, Any], zone: ZoneInfo) -> Extraction:
    # `null` or a missing list means nothing was found.
    raw_proposals = body.get("proposals") or []
    if not isinstance(raw_proposals, list):
        raise AIServiceError("proposals is not a list")
    raw_warnings = body.get("warnings") or []
    if not isinstance(raw_warnings, list):
        raise AIServiceError("warnings is not a list")

    warnings = [
        text
        for item in raw_warnings
        if isinstance(item, str) and (text := _text(item, WARNING_MAX, one_line=True))
    ][:MAX_WARNINGS]

    tasks: list[ExtractedTask] = []
    unreadable = 0
    for item in raw_proposals:
        try:
            proposal = _AIProposal.model_validate(item)
        except ValidationError:
            unreadable += 1
            continue
        title = _text(proposal.title, TITLE_MAX, one_line=True)
        if title is None:
            unreadable += 1
            continue
        deadline, deadline_unreadable = _deadline(proposal, zone)
        if deadline_unreadable:
            warnings.append(f"The deadline of “{title}” couldn't be read, so it has none. Please add it.")
        tasks.append(
            ExtractedTask(
                title=title,
                description=_text(proposal.description, DESCRIPTION_MAX),
                course=_text(proposal.course, COURSE_MAX, one_line=True),
                deadline=deadline,
                priority=_enum(TaskPriority, proposal.priority, TaskPriority.MEDIUM),
                category=_enum(TaskCategory, proposal.category, TaskCategory.OTHER),
                evidence=_text(proposal.evidence, EVIDENCE_MAX),
            )
        )

    if unreadable:
        if unreadable == 1:
            warnings.append("1 suggestion from the assistant couldn't be read and was left out.")
        else:
            warnings.append(
                f"{unreadable} suggestions from the assistant couldn't be read and were left out."
            )
    if len(tasks) > MAX_PROPOSALS:
        warnings.append(f"Only the first {MAX_PROPOSALS} suggested tasks are shown.")
        tasks = tasks[:MAX_PROPOSALS]
    return Extraction(tasks=tasks, warnings=warnings)


def _advised_minutes(value: Any) -> int | None:
    # bool is an int in Python; "true" minutes are no answer.
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
        return None
    if value in (float("inf"), float("-inf")):
        return None
    return max(ESTIMATED_MINUTES_MIN, min(ESTIMATED_MINUTES_MAX, int(round(value))))


def parse_plan_advice(body: Any, known_ids: set[uuid.UUID]) -> PlanAdvice:
    """Checks the AI's planning advice: unknown or repeated task ids are dropped,
    minutes are clamped to 15–1440, texts are cut. Raises AIServiceError when
    nothing usable is left, so the backend plans without the AI."""
    if not isinstance(body, dict):
        raise AIServiceError("answer is not an object")
    raw_tasks = body.get("tasks") or []
    if not isinstance(raw_tasks, list):
        raise AIServiceError("tasks is not a list")
    summary = body.get("summary")
    summary = _text(summary, SUMMARY_MAX) if isinstance(summary, str) else None

    advice: list[TaskAdvice] = []
    seen: set[uuid.UUID] = set()
    for item in raw_tasks:
        if not isinstance(item, dict):
            continue
        try:
            task_id = uuid.UUID(str(item.get("task_id", "")).strip())
        except ValueError:
            continue
        if task_id not in known_ids or task_id in seen:
            continue
        seen.add(task_id)
        rationale = item.get("rationale")
        advice.append(
            TaskAdvice(
                task_id=task_id,
                minutes=_advised_minutes(item.get("minutes")),
                rationale=_text(rationale, RATIONALE_MAX, one_line=True) if isinstance(rationale, str) else None,
            )
        )
    if not advice:
        raise AIServiceError("no usable advice")
    return PlanAdvice(tasks=advice, summary=summary)


def _json(response: "httpx2.Response") -> Any:
    try:
        return response.json()
    except ValueError as error:
        raise AIServiceError("answer is not JSON") from error


def _utc_iso(instant: datetime) -> str:
    return instant.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


class AIClient:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        timeout: float,
        transport: httpx2.BaseTransport | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
        max_concurrent_calls: int = 8,
        plan_advice_timeout: float = 60,
        document_timeout: float = 600,
        document_extract_timeout: float = 600,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._slots = threading.BoundedSemaphore(max_concurrent_calls)
        self._api_key = api_key
        self._timeout = timeout
        self._plan_advice_timeout = plan_advice_timeout
        self._document_timeout = document_timeout
        self._document_extract_timeout = document_extract_timeout
        self._transport = transport
        self._clock = clock

    @classmethod
    def from_settings(cls, settings: Settings) -> "AIClient":
        return cls(
            settings.AI_SERVICE_URL,
            settings.INTERNAL_API_KEY,
            settings.AI_TIMEOUT_SECONDS,
            max_concurrent_calls=settings.AI_MAX_CONCURRENT_CALLS,
            plan_advice_timeout=settings.AI_PLAN_ADVICE_TIMEOUT_SECONDS,
            document_timeout=settings.AI_DOCUMENT_TIMEOUT_SECONDS,
            document_extract_timeout=settings.AI_DOCUMENT_EXTRACT_TIMEOUT_SECONDS,
        )

    def _post(
        self,
        path: str,
        body: dict[str, Any],
        student_id: uuid.UUID,
        zone: ZoneInfo,
        timeout: float | None = None,
        *,
        limited: bool = True,
    ) -> Any:
        """POST a JSON body and return the JSON answer. `limited` calls count
        towards AI_MAX_CONCURRENT_CALLS (the app's waiting requests); the
        background work (documents, extraction jobs) runs outside that limit."""
        if limited and not self._slots.acquire(blocking=False):
            raise AIServiceError("too many calls at once")
        try:
            response = self._request("POST", path, student_id, zone, timeout or self._timeout, json=body)
        finally:
            if limited:
                self._slots.release()
        if response.status_code != 200:
            raise AIServiceError(f"answered {response.status_code}")
        return _json(response)

    def _request(
        self, method: str, path: str, student_id: uuid.UUID, zone: ZoneInfo | None, timeout: float, **kwargs: Any
    ) -> "httpx2.Response":
        headers = {
            "X-Internal-API-Key": self._api_key,
            # Passed on by the AI service to the backend's MCP tools (issue #9).
            "X-Student-ID": str(student_id),
            "X-Timezone": (zone.key if zone is not None else None) or "UTC",
        }
        try:
            with httpx2.Client(transport=self._transport, timeout=timeout) as client:
                return client.request(method, self._base_url + path, headers=headers, **kwargs)
        except httpx2.TimeoutException as error:
            raise AIServiceError("timed out") from error
        except httpx2.HTTPError as error:
            raise AIServiceError(f"request failed: {type(error).__name__}") from error

    def extract_tasks(self, *, student_id: uuid.UUID, text: str, zone: ZoneInfo) -> Extraction:
        """Proposed tasks in `text`. The current time and the student's zone let
        the AI resolve relative dates like "next Friday"."""
        body = {
            "student_id": str(student_id),
            "message": text,
            "timezone": zone.key or "UTC",
            "current_time_utc": _utc_iso(self._clock()),
        }
        try:
            return parse_extraction(self._post(EXTRACT_PATH, body, student_id, zone), zone)
        except AIServiceError as error:
            logger.warning("AI service: extract-tasks failed (%s)", error.reason)
            raise

    def extract_tasks_from_document(
        self, *, student_id: uuid.UUID, document_id: uuid.UUID, zone: ZoneInfo
    ) -> Extraction:
        """Proposed tasks in one of the student's ready documents (contract
        decision 9). The AI service reads its own chunks of it; this runs in a
        job, so it may take up to AI_DOCUMENT_EXTRACT_TIMEOUT_SECONDS."""
        body = {
            "student_id": str(student_id),
            "document_id": str(document_id),
            "timezone": zone.key or "UTC",
            "current_time_utc": _utc_iso(self._clock()),
        }
        try:
            raw = self._post(
                EXTRACT_PATH, body, student_id, zone, self._document_extract_timeout, limited=False
            )
            return parse_extraction(raw, zone)
        except AIServiceError as error:
            logger.warning("AI service: extract-tasks for a document failed (%s)", error.reason)
            raise

    def ingest_document(
        self, *, student_id: uuid.UUID, document_id: uuid.UUID, filename: str, content_type: str, path: Path
    ) -> Ingested:
        """Sends a stored file to the AI service for extraction, chunking and
        embeddings. Raises DocumentRejected for a file it can't read, and
        AIServiceError for anything else (down, slow, an error, an odd answer)."""
        data = {"document_id": str(document_id), "filename": filename, "content_type": content_type}
        with path.open("rb") as file:
            response = self._request(
                "POST",
                DOCUMENTS_PATH,
                student_id,
                None,
                self._document_timeout,
                data=data,
                files={"file": (filename, file, content_type)},
            )
        if response.status_code == 422:
            message = _rejection_message(response)
            if message is not None:
                raise DocumentRejected(message)
        if response.status_code != 200:
            logger.warning("AI service: documents answered %d", response.status_code)
            raise AIServiceError(f"answered {response.status_code}")
        return parse_ingested(_json(response))

    def delete_document(self, *, student_id: uuid.UUID, document_id: uuid.UUID) -> None:
        """Asks the AI service to delete a document's chunks. `404` counts as
        done; anything else that isn't `2xx` raises AIServiceError (retried later)."""
        response = self._request("DELETE", f"{DOCUMENTS_PATH}/{document_id}", student_id, None, self._timeout)
        if response.status_code not in (200, 202, 204, 404):
            raise AIServiceError(f"answered {response.status_code}")

    def ask(
        self, *, student_id: uuid.UUID, question: str, documents: list[SourceDocument], zone: ZoneInfo
    ) -> Answer:
        """An answer from the student's documents (`assistant/ask`), with checked citations."""
        body = {
            "student_id": str(student_id),
            "question": question,
            "document_ids": [str(document.id) for document in documents],
            "timezone": zone.key or "UTC",
            "current_time_utc": _utc_iso(self._clock()),
        }
        try:
            return parse_answer(self._post(ASK_PATH, body, student_id, zone), documents)
        except AIServiceError as error:
            logger.warning("AI service: ask failed (%s)", error.reason)
            raise

    def chat(
        self,
        *,
        student_id: uuid.UUID,
        conversation_id: uuid.UUID,
        message: str,
        history: list[ChatTurn],
        documents: list[SourceDocument],
        zone: ZoneInfo,
    ) -> ChatAnswer:
        """The assistant's answer to `message`. `history` is the conversation so
        far, oldest first; the AI service stores nothing itself. `documents` are
        the ones it may search (always an explicit list, decision 7)."""
        body = {
            "student_id": str(student_id),
            "conversation_id": str(conversation_id),
            "message": message,
            "history": [{"role": turn.role, "content": turn.content} for turn in history],
            "document_ids": [str(document.id) for document in documents],
            "timezone": zone.key or "UTC",
            "current_time_utc": _utc_iso(self._clock()),
        }
        try:
            answer = parse_chat_answer(self._post(CHAT_PATH, body, student_id, zone), zone, documents)
        except AIServiceError as error:
            logger.warning("AI service: chat failed (%s)", error.reason)
            raise
        if answer.warnings:
            logger.info("AI service: chat answer had %d warnings", len(answer.warnings))
        return answer


    def plan_advice(
        self, *, student_id: uuid.UUID, zone: ZoneInfo, request: dict[str, Any], known_ids: set[uuid.UUID]
    ) -> PlanAdvice:
        """The AI's advice for a study plan. `request` holds the period, the
        daily limit, the free times and the tasks (see the module docstring).
        Waits at most AI_PLAN_ADVICE_TIMEOUT_SECONDS."""
        body = {
            "student_id": str(student_id),
            "timezone": zone.key or "UTC",
            "current_time_utc": _utc_iso(self._clock()),
            **request,
        }
        try:
            raw = self._post(PLAN_ADVICE_PATH, body, student_id, zone, self._plan_advice_timeout)
            return parse_plan_advice(raw, known_ids)
        except AIServiceError as error:
            logger.warning("AI service: plan-advice failed (%s); planning without it", error.reason)
            raise


def get_ai_client(request: Request) -> AIClient:
    return request.app.state.ai_client


AI = Annotated[AIClient, Depends(get_ai_client)]
