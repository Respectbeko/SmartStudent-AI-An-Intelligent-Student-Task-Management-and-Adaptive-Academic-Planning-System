"""The `task_extraction` job (contract "Jobs", decision 9 of "Backend decisions (Sprint 4)").

`tasks/extract` with a `document_id` checks the document, stores a queued Job
and answers `202`; this job then runs after the response:

1. the document must still be the student's and `ready`;
2. the AI service finds the tasks in its own chunks of it (`extract-tasks`
   with `document_id`, at most AI_DOCUMENT_EXTRACT_TIMEOUT_SECONDS);
3. the proposals are stored like any others (24 h), with `source_document_id`
   set to that document, together with a TaskExtraction holding the warnings;
4. the job `succeeded` with the extraction's id as `result_id`, which
   `GET tasks/extract/{id}` reads.

Any failure ends the job `failed` with a student-readable `error_message`.
No database transaction is open during the AI call.
"""

import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.ai_client import AIClient, AIServiceError
from app.clock import Clock
from app.config import Settings
from app.models import Document, DocumentStatus, Job, JobStatus, TaskExtraction

logger = logging.getLogger(__name__)

JOB_TYPE = "task_extraction"

EXTRACTION_FAILED = "The tasks in this document couldn't be found. Please try again."
DOCUMENT_GONE = "This document was deleted or can't be used any more, so no tasks were found."
EXTRACTION_AI_UNAVAILABLE = "The AI assistant isn't available right now, so no tasks were found. Please try again later."


@dataclass(frozen=True)
class ExtractionRequest:
    student_id: uuid.UUID
    document_id: uuid.UUID
    zone: ZoneInfo


def _finish(job: Job, now: datetime, *, result_id: uuid.UUID | None, error: str | None) -> None:
    job.status = JobStatus.SUCCEEDED if error is None else JobStatus.FAILED
    job.result_id = result_id
    job.error_message = error
    job.updated_at = now


def run_task_extraction_job(
    job_id: uuid.UUID,
    request: ExtractionRequest,
    *,
    open_session: Callable[[], Session],
    ai: AIClient,
    settings: Settings,
    clock: Clock,
) -> None:
    try:
        _run(job_id, request, open_session=open_session, ai=ai, settings=settings, clock=clock)
    except Exception:
        logger.exception("task extraction job %s failed", job_id)
        with open_session() as session:
            job = session.get(Job, job_id)
            if job is not None and job.status in (JobStatus.QUEUED, JobStatus.RUNNING):
                _finish(job, clock(), result_id=None, error=EXTRACTION_FAILED)
                session.commit()


def _document_ready(session: Session, request: ExtractionRequest) -> bool:
    document = session.get(Document, request.document_id)
    return (
        document is not None
        and document.student_id == request.student_id
        and document.status is DocumentStatus.READY
    )


def _run(
    job_id: uuid.UUID,
    request: ExtractionRequest,
    *,
    open_session: Callable[[], Session],
    ai: AIClient,
    settings: Settings,
    clock: Clock,
) -> None:
    # Imported here: app.routers.tasks starts this job.
    from app.routers.tasks import new_proposal

    with open_session() as session:
        job = session.get(Job, job_id)
        if job is None or job.status is not JobStatus.QUEUED:
            return
        if not _document_ready(session, request):
            _finish(job, clock(), result_id=None, error=DOCUMENT_GONE)
            session.commit()
            return
        job.status = JobStatus.RUNNING
        job.updated_at = clock()
        # Ends the transaction: no connection is held while the AI works.
        session.commit()

    error: str | None = None
    try:
        extraction = ai.extract_tasks_from_document(
            student_id=request.student_id, document_id=request.document_id, zone=request.zone
        )
    except AIServiceError:
        extraction = None
        error = EXTRACTION_AI_UNAVAILABLE

    with open_session() as session:
        job = session.get(Job, job_id)
        # Gone, or already reported as failed by `GET jobs/{id}` (took too long).
        if job is None or job.status is not JobStatus.RUNNING:
            return
        now = clock()
        if extraction is None:
            _finish(job, now, result_id=None, error=error)
            session.commit()
            return
        expires_at = now + timedelta(hours=settings.PROPOSAL_TTL_HOURS)
        result = TaskExtraction(
            student_id=request.student_id,
            document_id=request.document_id,
            warnings=extraction.warnings,
            created_at=now,
            expires_at=expires_at,
        )
        session.add(result)
        session.flush()
        for index, found in enumerate(extraction.tasks):
            proposal = new_proposal(request.student_id, found, expires_at)
            # The requested document, never one the AI names (decision 9).
            proposal.source_document_id = request.document_id
            proposal.extraction_id = result.id
            # Keeps the AI's order when the result is read back.
            proposal.created_at = now + timedelta(microseconds=index)
            session.add(proposal)
        _finish(job, now, result_id=result.id, error=None)
        session.commit()
