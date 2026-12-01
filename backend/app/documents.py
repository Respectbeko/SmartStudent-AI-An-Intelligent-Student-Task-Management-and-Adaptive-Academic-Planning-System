"""Documents: access rules, processing and deletion (contract "Backend decisions
(Sprint 4)", 1 and 4–7).

Processing (4): after the upload's `202`, `DocumentProcessor` handles one
document at a time per backend (one Ollama):

1. a PDF's page count (stored as `page_count`; over MAX_DOCUMENT_PAGES fails)
   and an image's size (over MAX_IMAGE_PIXELS fails) are checked here;
2. the file goes to the AI service (`POST /internal/v1/documents`, at most
   AI_DOCUMENT_TIMEOUT_SECONDS); for DOCX its `page_count` is used;
3. the document becomes `ready`, or `failed` with a student-readable message.

A document still `processing` DOCUMENT_STALE_MINUTES after processing started
is reported as `failed`, e.g. after a restart. The time spent waiting for its
turn doesn't count: with one document at a time and a 10-minute AI timeout, a
few uploads in a row can wait longer than that. Documents still waiting when
the backend starts are queued again (`resume`), and one that somehow never got
its turn is reported as `failed` after DOCUMENT_QUEUE_STALE_HOURS.

Deletion (5): the row and the file go at once; the AI service is then asked
to delete the chunks. Until it confirms, a PendingDocumentDeletion row stays
and is retried in the background. Answers can't use a deleted document
meanwhile anyway, because the AI only searches the documents the backend
names (7), and citations to anything else are dropped.
"""

import logging
import queue
import threading
import uuid
from collections.abc import Callable, Iterable
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai_client import AIClient, AIServiceError, DocumentRejected, SourceDocument
from app.clock import Clock
from app.config import Settings
from app.models import Document, DocumentStatus, PendingDocumentDeletion
from app.uploads import DOCX, IMAGE_TYPES, PDF, UnreadableFile, image_pixels, pdf_page_count

logger = logging.getLogger(__name__)

DOCUMENT_NOT_FOUND = "This document doesn't exist or was deleted."
DOCUMENT_PROCESSING = "This document is still being processed. Try again when it's ready."
DOCUMENT_FAILED = "This document couldn't be processed, so it can't be used."
PROCESSING_FAILED = "This document couldn't be processed. Please try uploading it again."


def too_many_pages(pages: int, limit: int) -> str:
    return f"This document has {pages} pages. Documents can have at most {limit} pages."


def image_too_large(pixels: int) -> str:
    return (
        f"This image has {pixels / 1_000_000:.1f} megapixels, more than about 20."
        " Upload a smaller image."
    )


def stored_path(settings: Settings, document: Document) -> Path:
    """Where the file is kept. `file_path` holds only the name (the document id)."""
    return Path(settings.UPLOAD_DIR) / document.file_path


def parse_id(raw: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(raw)
    except ValueError:
        return None


# --- Status --------------------------------------------------------------------


def is_stale(document: Document, now: datetime, settings: Settings) -> bool:
    if document.status is not DocumentStatus.PROCESSING:
        return False
    if document.processing_started_at is not None:
        return document.processing_started_at <= now - timedelta(minutes=settings.DOCUMENT_STALE_MINUTES)
    # Still waiting for its turn (see the module docstring).
    return document.uploaded_at <= now - timedelta(hours=settings.DOCUMENT_QUEUE_STALE_HOURS)


def fail_stale(documents: Iterable[Document], now: datetime, settings: Settings) -> bool:
    """Marks documents processing for too long as failed. True if any changed
    (the caller commits)."""
    changed = False
    for document in documents:
        if is_stale(document, now, settings):
            document.status = DocumentStatus.FAILED
            document.error_message = PROCESSING_FAILED
            changed = True
    return changed


def own_document(db: Session, student_id: uuid.UUID, raw_id: str) -> Document:
    """The student's document; unknown, malformed or another student's id is `404`."""
    parsed = parse_id(raw_id)
    document = None
    if parsed is not None:
        document = db.scalar(select(Document).where(Document.id == parsed, Document.student_id == student_id))
    if document is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=DOCUMENT_NOT_FOUND)
    return document


def ready_documents(
    db: Session, student_id: uuid.UUID, document_ids: list[uuid.UUID] | None, now: datetime, settings: Settings
) -> list[Document]:
    """The documents the AI may use (decisions 6 and 7).

    `None` means all of the student's `ready` documents, newest first. A list
    must name the student's own documents (else `404`), all `ready` (else
    `409`); they come back in the order given, each once.
    """
    if document_ids is None:
        return list(
            db.scalars(
                select(Document)
                .where(Document.student_id == student_id, Document.status == DocumentStatus.READY)
                .order_by(Document.uploaded_at.desc(), Document.id)
            )
        )
    wanted = list(dict.fromkeys(document_ids))
    found = {
        document.id: document
        for document in db.scalars(
            select(Document).where(Document.student_id == student_id, Document.id.in_(wanted))
        )
    }
    if len(found) != len(wanted):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=DOCUMENT_NOT_FOUND)
    documents = [found[document_id] for document_id in wanted]
    if fail_stale(documents, now, settings):
        db.commit()
    for document in documents:
        if document.status is DocumentStatus.PROCESSING:
            raise HTTPException(status.HTTP_409_CONFLICT, detail=DOCUMENT_PROCESSING)
        if document.status is DocumentStatus.FAILED:
            raise HTTPException(status.HTTP_409_CONFLICT, detail=DOCUMENT_FAILED)
    return documents


def as_sources(documents: Iterable[Document]) -> list[SourceDocument]:
    # Citation pages are for PDFs only: a DOCX's page_count (from the AI
    # service) mustn't let its citations name a page.
    return [
        SourceDocument(id=d.id, name=d.filename, page_count=d.page_count if d.content_type == PDF else None)
        for d in documents
    ]


def still_ready(db: Session, student_id: uuid.UUID, sources: list[SourceDocument]) -> list[SourceDocument]:
    """Of `sources`, those still `ready` now (none was deleted while the AI answered)."""
    if not sources:
        return []
    ready = set(
        db.scalars(
            select(Document.id).where(
                Document.student_id == student_id,
                Document.id.in_([s.id for s in sources]),
                Document.status == DocumentStatus.READY,
            )
        )
    )
    return [source for source in sources if source.id in ready]


# --- Deletion --------------------------------------------------------------------


def remember_deletion(db: Session, document_id: uuid.UUID, student_id: uuid.UUID, now: datetime) -> None:
    """Records that the AI service must delete this document's chunks (in the caller's transaction)."""
    if db.get(PendingDocumentDeletion, document_id) is None:
        db.add(PendingDocumentDeletion(document_id=document_id, student_id=student_id, created_at=now))


def remove_file(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError as error:
        # E.g. on Windows while the processor still reads it; it removes the file when done.
        logger.warning("couldn't delete an uploaded file yet (%s)", type(error).__name__)


def retry_deletions(
    open_session: Callable[[], Session],
    ai: AIClient,
    clock: Clock,
    *,
    document_id: uuid.UUID | None = None,
    limit: int = 100,
) -> int:
    """Asks the AI service to delete the chunks of deleted documents (all
    pending ones, or only `document_id`). Returns how many are still pending."""
    with open_session() as session:
        query = select(PendingDocumentDeletion).order_by(PendingDocumentDeletion.created_at)
        if document_id is not None:
            query = query.where(PendingDocumentDeletion.document_id == document_id)
        pending = [(p.document_id, p.student_id) for p in session.scalars(query.limit(limit))]
        session.commit()

    left = 0
    for pending_id, student_id in pending:
        try:
            ai.delete_document(student_id=student_id, document_id=pending_id)
            done = True
        except AIServiceError as error:
            logger.info("AI service: deleting a document's chunks failed (%s); retrying later", error.reason)
            done = False
        with open_session() as session:
            row = session.get(PendingDocumentDeletion, pending_id)
            if row is None:
                continue
            if done:
                session.delete(row)
            else:
                row.attempts += 1
                row.last_attempt_at = clock()
                left += 1
            session.commit()
    return left


# --- Processing ------------------------------------------------------------------


class DocumentProcessor:
    """Processes uploaded documents one at a time, in a background thread.

    With `inline=True` (tests), `submit` processes the document right away in
    the caller's thread.
    """

    def __init__(
        self,
        open_session: Callable[[], Session],
        ai: Callable[[], AIClient],
        settings: Settings,
        clock: Callable[[], Clock],
        *,
        inline: bool = False,
    ) -> None:
        # `ai` and `clock` are looked up per document, so tests can replace them.
        self._open_session = open_session
        self._ai = ai
        self._settings = settings
        self._clock = clock
        self.inline = inline
        self._queue: queue.Queue[uuid.UUID] = queue.Queue()
        self._one_at_a_time = threading.Lock()
        self._thread: threading.Thread | None = None
        self._thread_lock = threading.Lock()

    def submit(self, document_id: uuid.UUID) -> None:
        if self.inline:
            self.process(document_id)
            return
        self._queue.put(document_id)
        with self._thread_lock:
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._loop, name="document-processor", daemon=True)
                self._thread.start()

    def resume(self) -> int:
        """Queues the documents that were waiting for their turn when the
        backend stopped (oldest first). Returns how many."""
        with self._open_session() as session:
            waiting = list(
                session.scalars(
                    select(Document.id)
                    .where(Document.status == DocumentStatus.PROCESSING, Document.processing_started_at.is_(None))
                    .order_by(Document.uploaded_at, Document.id)
                )
            )
            session.commit()
        for document_id in waiting:
            self.submit(document_id)
        return len(waiting)

    def _loop(self) -> None:
        while True:
            document_id = self._queue.get()
            try:
                self.process(document_id)
            except Exception:
                # E.g. the database was down while recording a failure. The
                # thread must live on for the documents queued after this one.
                logger.exception("document processor: %s left unfinished", document_id)

    def process(self, document_id: uuid.UUID) -> None:
        with self._one_at_a_time:
            try:
                self._process(document_id)
            except Exception:
                logger.exception("processing document %s failed", document_id)
                self._fail(document_id, PROCESSING_FAILED)

    def _fail(self, document_id: uuid.UUID, message: str, path: Path | None = None) -> None:
        """Marks the document failed. If it was deleted meanwhile, removes its
        file at `path`, which the delete may not have managed (see `remove_file`)."""
        with self._open_session() as session:
            document = session.get(Document, document_id)
            if document is not None and document.status is DocumentStatus.PROCESSING:
                document.status = DocumentStatus.FAILED
                document.error_message = message
                session.commit()
        if document is None and path is not None:
            remove_file(path)

    def _process(self, document_id: uuid.UUID) -> None:
        settings = self._settings
        clock = self._clock()
        with self._open_session() as session:
            document = session.get(Document, document_id)
            if document is None or document.status is not DocumentStatus.PROCESSING:
                return
            now = clock()
            if fail_stale([document], now, settings):  # waited DOCUMENT_QUEUE_STALE_HOURS
                session.commit()
                return
            document.processing_started_at = now
            student_id = document.student_id
            filename = document.filename
            content_type = document.content_type
            path = stored_path(settings, document)
            # Ends the transaction: no connection is held while the AI works.
            session.commit()

        page_count: int | None = None
        try:
            if content_type == PDF:
                page_count = pdf_page_count(path)
                if page_count > settings.MAX_DOCUMENT_PAGES:
                    self._fail(document_id, too_many_pages(page_count, settings.MAX_DOCUMENT_PAGES))
                    return
            elif content_type in IMAGE_TYPES:
                pixels = image_pixels(path, content_type)
                if pixels > settings.MAX_IMAGE_PIXELS:
                    self._fail(document_id, image_too_large(pixels))
                    return
        except UnreadableFile as error:
            self._fail(document_id, str(error))
            return
        except FileNotFoundError:
            self._fail(document_id, PROCESSING_FAILED)  # deleted meanwhile, or lost
            return

        ai = self._ai()
        try:
            ingested = ai.ingest_document(
                student_id=student_id,
                document_id=document_id,
                filename=filename,
                content_type=content_type,
                path=path,
            )
        except DocumentRejected as error:
            self._fail(document_id, str(error), path)
            return
        except FileNotFoundError:
            self._fail(document_id, PROCESSING_FAILED)
            return
        except AIServiceError:
            # A timeout can leave some chunks behind on the AI service.
            self._fail_after_ingest(document_id, student_id, PROCESSING_FAILED, ai, clock, path)
            return

        if content_type == DOCX:
            page_count = ingested.page_count
            if page_count is not None and page_count > settings.MAX_DOCUMENT_PAGES:
                message = too_many_pages(page_count, settings.MAX_DOCUMENT_PAGES)
                self._fail_after_ingest(document_id, student_id, message, ai, clock, path)
                return

        with self._open_session() as session:
            document = session.get(Document, document_id)
            if document is None:
                # Deleted while the AI service read it: its delete may have come
                # first, so the new chunks must be deleted again.
                remember_deletion(session, document_id, student_id, clock())
                session.commit()
                remove_file(path)
                retry_deletions(self._open_session, ai, clock, document_id=document_id)
                return
            # Already reported as failed (it took too long), or too late now: it
            # may have been reported as failed. Either way it never becomes ready.
            too_late = document.status is not DocumentStatus.PROCESSING or fail_stale(
                [document], clock(), settings
            )
            if not too_late:
                document.status = DocumentStatus.READY
                document.page_count = page_count
                document.error_message = None
            session.commit()
        if too_late:
            self._forget_chunks(document_id, student_id, ai, clock)

    def _fail_after_ingest(
        self, document_id: uuid.UUID, student_id: uuid.UUID, message: str, ai: AIClient, clock: Clock, path: Path
    ) -> None:
        """Fails a document the AI service may already hold chunks of, and has
        them deleted, since a failed document is never processed again."""
        self._fail(document_id, message, path)
        self._forget_chunks(document_id, student_id, ai, clock)

    def _forget_chunks(self, document_id: uuid.UUID, student_id: uuid.UUID, ai: AIClient, clock: Clock) -> None:
        with self._open_session() as session:
            remember_deletion(session, document_id, student_id, clock())
            session.commit()
        retry_deletions(self._open_session, ai, clock, document_id=document_id)
