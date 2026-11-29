import logging
import uuid
from typing import Annotated

from fastapi import Depends, FastAPI, Form, Request, Response, UploadFile
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from app.agents.chat_orchestrator import (
    CHANGE_TASKS_REPLY,
    retrieve_tasks_if_needed,
)
from app.agents.chat_reply import generate_chat_reply
from app.agents.plan_advice import (
    resolve_planning_inputs,
    run_plan_advice_llm,
)
from app.agents.task_extraction import extract_task_proposals
from app.agents.workflow import (
    NO_TIME_FOR_REPLY,
    ChatWorkflowState,
    PlanningAgent,
    ReplyAgent,
    TaskAgent,
    run_chat_workflow,
)
from app.errors import UpstreamServiceError
from app.rag import delete_document, extractors, ingest_document
from app.rag.extractors import DocumentParseError
from app.rag.qa import answer_document_question, extract_tasks_from_document
from app.schemas.chat import ChatRequest, ChatResponse
from app.schemas.documents import AskRequest, AskResponse, IngestDocumentResponse
from app.schemas.extraction import ExtractTasksRequest, ExtractTasksResponse
from app.schemas.plan_advice import PlanAdviceRequest, PlanAdviceResponse
from app.security import InternalCaller, require_internal_caller


logger = logging.getLogger(__name__)


app = FastAPI(
    title="SmartStudent AI Service",
    version="0.1.0",
)


@app.exception_handler(UpstreamServiceError)
async def upstream_service_error_handler(
    request: Request,
    error: UpstreamServiceError,
) -> JSONResponse:
    """A controlled 503 with a safe detail, never the internal exception."""

    logger.warning(
        "Upstream AI failure (%s).",
        type(error).__name__,
    )
    return JSONResponse(
        status_code=503,
        content={"detail": error.detail},
    )


@app.exception_handler(DocumentParseError)
async def document_parse_error_handler(
    request: Request,
    error: DocumentParseError,
) -> JSONResponse:
    """A `422` the backend shows the student as the document's error.

    The message is one plain sentence from the extractor; nothing about the
    file or the internals is added here.
    """

    message = " ".join(str(error).split())[: extractors.MESSAGE_MAX - 1]

    return JSONResponse(
        status_code=422,
        content={"error_message": message},
    )


# The chat's fixed replies, as tests and callers know them from here.
__all__ = ["CHANGE_TASKS_REPLY", "NO_TIME_FOR_REPLY", "app"]


@app.get("/health")
def health_check():
    return {"status": "healthy"}


@app.post("/internal/v1/chat", response_model=ChatResponse)
async def chat(
    request: ChatRequest,
    caller: Annotated[InternalCaller, Depends(require_internal_caller)],
) -> ChatResponse:
    """Answer a chat message through the agent workflow (workflow.py).

    A request for the task list is answered from MCP, a described task as a
    proposal, a planning request ("help me plan my week") as the Planning
    Agent's suggested order of the open tasks the Task Agent handed on (all
    as template text, so the backend's data is shown exactly). Anything
    else, such as a general study question, gets the model's own answer.
    """

    state = ChatWorkflowState(request=request, student_id="")

    # Identity comes from the authenticated header, never from the body.
    caller.verify_student(request.student_id)
    state.student_id = caller.student_id

    # The agents get this module's functions, so each can be replaced in
    # tests here.
    return await run_chat_workflow(
        state,
        task_agent=TaskAgent(
            retrieve=retrieve_tasks_if_needed,
            extract=extract_task_proposals,
        ),
        planning_agent=PlanningAgent(advise=run_plan_advice_llm),
        reply_agent=ReplyAgent(generate=generate_chat_reply),
    )


@app.post(
    "/internal/v1/extract-tasks",
    response_model=ExtractTasksResponse,
)
async def extract_tasks_endpoint(
    request: ExtractTasksRequest,
    caller: Annotated[InternalCaller, Depends(require_internal_caller)],
) -> ExtractTasksResponse:
    """Extract academic task proposals from a message or a document.

    With a `document_id` the proposals are read out of the student's stored
    chunks (contract decision 9); otherwise out of the message. Either way
    they are only proposals: nothing is saved here.
    """

    caller.verify_student(request.student_id)

    if request.document_id and request.document_id.strip():
        document_id = _document_id(request.document_id)

        result = await run_in_threadpool(
            extract_tasks_from_document,
            student_id=caller.student_id,
            document_id=document_id,
            timezone_name=request.timezone,
            current_time_utc=request.current_time_utc,
            message=request.message,
        )
    else:
        result = await run_in_threadpool(
            extract_task_proposals,
            student_text=request.message,
            timezone_name=request.timezone,
            current_time_utc=request.current_time_utc,
        )

    return ExtractTasksResponse(
        proposals=result.proposals,
        warnings=result.warnings,
    )


@app.post(
    "/internal/v1/ask",
    response_model=AskResponse,
)
async def ask_endpoint(
    request: AskRequest,
    caller: Annotated[InternalCaller, Depends(require_internal_caller)],
) -> AskResponse:
    """Answer a question from the student's documents (Sprint 4).

    Identity comes from the authenticated header, never from the body. With
    no matching chunk the model is not called: the answer says the
    documents don't hold it.
    """

    caller.verify_student(request.student_id)

    # Every named document must be an id the backend could have sent; an
    # unknown one is a 422 rather than a silently narrower search.
    document_ids = None

    if request.document_ids is not None:
        document_ids = [
            _document_id(document_id)
            for document_id in request.document_ids
        ]

    return await run_in_threadpool(
        answer_document_question,
        student_id=caller.student_id,
        question=request.question,
        document_ids=document_ids,
        timezone_name=request.timezone,
        current_time_utc=request.current_time_utc,
    )


@app.post(
    "/internal/v1/plan-advice",
    response_model=PlanAdviceResponse,
)
async def plan_advice_endpoint(
    request: PlanAdviceRequest,
    caller: Annotated[InternalCaller, Depends(require_internal_caller)],
) -> PlanAdviceResponse:
    """Advise on the student's open tasks for a study plan (Sprint 3).

    The planning period, the daily limit, the free times and the tasks come
    from the request; anything missing is read from the backend over MCP
    with the student's identity from the header. What comes back is only
    advice: the backend's scheduler places the sessions.
    """

    caller.verify_student(request.student_id)

    free_times, tasks = await resolve_planning_inputs(
        request,
        caller.student_id,
    )

    return await run_in_threadpool(
        run_plan_advice_llm,
        request=request,
        free_times=free_times,
        tasks=tasks,
    )


def _document_id(raw: str) -> str:
    """The document id from the request, or a student-readable `422`."""

    try:
        return str(uuid.UUID(raw.strip()))
    except (ValueError, AttributeError):
        raise DocumentParseError(extractors.UNREADABLE_DOCUMENT) from None


@app.post(
    "/internal/v1/documents",
    response_model=IngestDocumentResponse,
)
async def ingest_document_endpoint(
    file: UploadFile,
    document_id: Annotated[str, Form()],
    filename: Annotated[str, Form()],
    content_type: Annotated[str, Form()],
    caller: Annotated[InternalCaller, Depends(require_internal_caller)],
) -> IngestDocumentResponse:
    """Read, chunk, embed and store one of the student's documents (Sprint 4).

    Identity comes from the authenticated header, never from the form. A file
    that can't be read is a `422` with the reason; a failure of the model or
    the store is a `503`.
    """

    document_uuid = _document_id(document_id)
    content = await file.read()

    page_count, warnings = await run_in_threadpool(
        ingest_document,
        content=content,
        content_type=content_type,
        filename=filename,
        student_id=caller.student_id,
        document_id=document_uuid,
    )

    return IngestDocumentResponse(
        page_count=page_count,
        warnings=warnings,
    )


@app.delete("/internal/v1/documents/{document_id}")
async def delete_document_endpoint(
    document_id: str,
    caller: Annotated[InternalCaller, Depends(require_internal_caller)],
) -> Response:
    """Delete one document's chunks (Sprint 4).

    Always `204`, also for an id that was never ingested: the backend counts
    a delete as done, and it must be safe to repeat.
    """

    document_uuid = _document_id(document_id)

    await run_in_threadpool(
        delete_document,
        student_id=caller.student_id,
        document_id=document_uuid,
    )

    return Response(status_code=204)
