"""Documents and the academic assistant (contract "Documents and academic
assistant" and "Backend decisions (Sprint 4)").

- `POST documents` checks the upload (size, real type, the 50-document limit),
  stores the file under UPLOAD_DIR named by the document's id, and answers
  `202` with the document `processing`; `app.documents.DocumentProcessor`
  then sends it to the AI service.
- `GET documents`, `GET documents/{id}`: the student's documents, newest first.
- `DELETE documents/{id}`: the row and the file at once, the AI service's
  chunks right after (retried until it answers).
- `POST assistant/ask`: an answer from the student's ready documents, with
  checked citations; nothing is stored.

Every query is scoped to the signed-in student: another student's document is
answered exactly like a missing one (`404`).
"""

import os
import shutil
import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, select

from app.ai_client import AI, ANSWERED, NO_EVIDENCE, AIServiceError, Answer
from app.clock import AppClock
from app.config import Settings
from app.database import DbSession
from app.documents import (
    DocumentProcessor,
    as_sources,
    fail_stale,
    own_document,
    ready_documents,
    remember_deletion,
    remove_file,
    retry_deletions,
    still_ready,
    stored_path,
)
from app.models import Document, DocumentStatus, Student
from app.schemas.chat import CitationResponse
from app.schemas.document import AnswerResponse, AskRequest, DocumentResponse
from app.security import AppSettings, CurrentStudent
from app.timezones import RequestZone
from app.uploads import (
    SUPPORTED_TYPES,
    TYPE_MISMATCH,
    UNPACKS_TOO_LARGE,
    UNSUPPORTED,
    Upload,
    UnpacksTooLarge,
    clean_filename,
    detect_type,
    read_upload,
)

router = APIRouter(prefix="/documents", tags=["Documents"])
assistant_router = APIRouter(prefix="/assistant", tags=["Assistant"])

COPY_CHUNK = 1024 * 1024


def too_many_documents(limit: int) -> str:
    return f"You have {limit} documents. Delete one to upload another."


def get_processor(request: Request) -> DocumentProcessor:
    return request.app.state.documents


Processor = Annotated[DocumentProcessor, Depends(get_processor)]


async def _read_upload(request: Request, settings: AppSettings) -> Upload:
    return await read_upload(request, settings.MAX_FILE_SIZE_BYTES)


# Declared after CurrentStudent in the endpoint, so a request without a valid
# token is a 401 before its body is read.
UploadedFile = Annotated[Upload, Depends(_read_upload)]


def _store(upload: Upload, document_id: uuid.UUID, settings: Settings) -> tuple[str, str]:
    """Writes the file under UPLOAD_DIR and checks its real type. Returns the
    stored name and the type; raises `415` (and keeps nothing) if it doesn't fit."""
    if upload.content_type not in SUPPORTED_TYPES:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail=UNSUPPORTED)
    folder = settings.UPLOAD_DIR
    folder.mkdir(parents=True, exist_ok=True)
    name = str(document_id)
    partial = folder / f"{name}.part"
    try:
        upload.file.file.seek(0)
        with partial.open("wb") as out:
            shutil.copyfileobj(upload.file.file, out, COPY_CHUNK)
        try:
            detected = detect_type(partial, settings.MAX_UNPACKED_BYTES)
        except UnpacksTooLarge:
            raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail=UNPACKS_TOO_LARGE) from None
        if detected is None:
            raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail=UNSUPPORTED)
        if detected != upload.content_type:
            raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail=TYPE_MISMATCH)
        os.replace(partial, folder / name)
    except BaseException:
        remove_file(partial)
        raise
    return name, detected


@router.post("", response_model=DocumentResponse, status_code=status.HTTP_202_ACCEPTED)
def upload_document(
    student: CurrentStudent,
    upload: UploadedFile,
    background: BackgroundTasks,
    db: DbSession,
    settings: AppSettings,
    clock: AppClock,
    processor: Processor,
) -> Document:
    """`202` with the document `processing` · `409` at the document limit ·
    `413` over 10 MB · `415` unsupported or mismatching type · `422` no file."""
    try:
        # Locks the student's row (PostgreSQL), so two uploads at once can't
        # both pass the limit.
        db.scalar(select(Student.id).where(Student.id == student.id).with_for_update())
        count = db.scalar(select(func.count()).select_from(Document).where(Document.student_id == student.id))
        if (count or 0) >= settings.MAX_DOCUMENTS_PER_STUDENT:
            raise HTTPException(
                status.HTTP_409_CONFLICT, detail=too_many_documents(settings.MAX_DOCUMENTS_PER_STUDENT)
            )
        document_id = uuid.uuid4()
        name, content_type = _store(upload, document_id, settings)
    finally:
        upload.file.file.close()

    document = Document(
        id=document_id,
        student_id=student.id,
        filename=clean_filename(upload.filename),
        content_type=content_type,
        file_path=name,
        file_size_bytes=upload.size,
        status=DocumentStatus.PROCESSING,
        uploaded_at=clock(),
    )
    db.add(document)
    try:
        db.commit()
    except BaseException:
        db.rollback()
        remove_file(settings.UPLOAD_DIR / name)
        raise
    background.add_task(processor.submit, document_id)
    return document


@router.get("", response_model=list[DocumentResponse])
def list_documents(student: CurrentStudent, db: DbSession, settings: AppSettings, clock: AppClock) -> list[Document]:
    """All of the student's documents (at most 50), newest first."""
    documents = list(
        db.scalars(
            select(Document)
            .where(Document.student_id == student.id)
            .order_by(Document.uploaded_at.desc(), Document.id.desc())
        )
    )
    if fail_stale(documents, clock(), settings):
        db.commit()
    return documents


@router.get("/{document_id}", response_model=DocumentResponse)
def get_document(
    document_id: str, student: CurrentStudent, db: DbSession, settings: AppSettings, clock: AppClock
) -> Document:
    """The app polls this until `ready` or `failed`."""
    document = own_document(db, student.id, document_id)
    if fail_stale([document], clock(), settings):
        db.commit()
    return document


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(
    document_id: str,
    request: Request,
    background: BackgroundTasks,
    student: CurrentStudent,
    db: DbSession,
    ai: AI,
    settings: AppSettings,
    clock: AppClock,
) -> Response:
    """`204`, also while processing. `404` when it's already gone, which the
    app treats as success. Tasks and proposals made from it stay."""
    document = own_document(db, student.id, document_id)
    path = stored_path(settings, document)
    remember_deletion(db, document.id, student.id, clock())
    db.delete(document)
    db.commit()
    remove_file(path)
    background.add_task(
        retry_deletions, request.app.state.open_session, ai, clock, document_id=document.id
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _answer_response(answer: Answer) -> AnswerResponse:
    return AnswerResponse(
        status=answer.status,  # type: ignore[arg-type]  # "answered" | "insufficient_evidence"
        answer=answer.answer,
        citations=[CitationResponse.model_validate(citation) for citation in answer.citations],
    )


@assistant_router.post("/ask", response_model=AnswerResponse)
def ask(
    payload: AskRequest,
    zone: RequestZone,
    student: CurrentStudent,
    db: DbSession,
    ai: AI,
    settings: AppSettings,
    clock: AppClock,
) -> AnswerResponse:
    """`200` answered or insufficient_evidence · `404`/`409` for `document_ids`
    · `422` · `503` when the AI fails. Synchronous; nothing is stored."""
    documents = ready_documents(db, student.id, payload.document_ids, clock(), settings)
    sources = as_sources(documents)
    if not sources:
        # Nothing to search (until web sources are agreed): no AI call.
        return _answer_response(NO_EVIDENCE)

    # End the read transaction so no database connection is held while the AI works.
    db.commit()
    try:
        answer = ai.ask(student_id=student.id, question=payload.question, documents=sources, zone=zone)
    except AIServiceError as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(error)) from None

    if answer.status == ANSWERED:
        # A document deleted while the AI answered must not come back.
        alive = {source.id for source in still_ready(db, student.id, sources)}
        citations = [citation for citation in answer.citations if citation.document_id in alive]
        if not citations:
            return _answer_response(NO_EVIDENCE)
        answer = Answer(status=ANSWERED, answer=answer.answer, citations=citations)
    return _answer_response(answer)
