import logging
from typing import Annotated

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from app.agents.chat_orchestrator import (
    detect_chat_intents,
    format_task_list,
    retrieve_tasks_if_needed,
)
from app.agents.task_extraction import extract_task_proposals
from app.errors import UpstreamServiceError
from app.schemas.chat import ChatRequest, ChatResponse
from app.schemas.extraction import ExtractTasksRequest, ExtractTasksResponse
from app.schemas.proposal import ProposalResponse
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


@app.get("/health")
def health_check():
    return {"status": "healthy"}


@app.post("/internal/v1/chat", response_model=ChatResponse)
async def chat(
    request: ChatRequest,
    caller: Annotated[InternalCaller, Depends(require_internal_caller)],
) -> ChatResponse:
    """Process chat messages using task retrieval and extraction."""

    # Identity comes from the authenticated header, never from the body.
    caller.verify_student(request.student_id)

    # Decide once whether this message asks for existing tasks, describes a
    # possible new task, or both. Greetings and unrelated questions do
    # neither, so they do not pay for an Ollama call.
    intents = detect_chat_intents(
        request.message,
        history=request.history,
    )

    # Retrieve existing tasks when requested.
    retrieved_tasks = await retrieve_tasks_if_needed(
        message=request.message,
        student_id=caller.student_id,
        timezone=request.timezone,
        history=request.history,
        intents=intents,
    )

    # Extract potential new tasks only when the message may describe one.
    # The reply is still template-based; history informs extraction, not a
    # generated conversational answer.
    result = ProposalResponse()

    if intents.extract_tasks:
        result = await run_in_threadpool(
            extract_task_proposals,
            student_text=request.message,
            timezone_name=request.timezone,
            current_time_utc=request.current_time_utc,
            history=request.history,
        )

    content_parts = []

    # Format existing tasks.
    if retrieved_tasks:
        content_parts.append(format_task_list(retrieved_tasks))

    # Describe newly detected task proposals.
    if result.proposals:
        titles = ", ".join(
            proposal.title for proposal in result.proposals
        )
        content_parts.append(
            f"I identified {len(result.proposals)} potential "
            f"academic task(s): {titles}. Please review the proposals."
        )

    if content_parts:
        content = "\n\n".join(content_parts)
    else:
        content = (
            "I couldn't identify a specific academic task in your "
            "message. Could you provide more details?"
        )

    return ChatResponse(
        content=content,
        proposals=result.proposals,
        warnings=result.warnings,
    )


@app.post(
    "/internal/v1/extract-tasks",
    response_model=ExtractTasksResponse,
)
def extract_tasks_endpoint(
    request: ExtractTasksRequest,
    caller: Annotated[InternalCaller, Depends(require_internal_caller)],
) -> ExtractTasksResponse:
    """Extract academic task proposals from a backend request."""

    caller.verify_student(request.student_id)

    result = extract_task_proposals(
        student_text=request.message,
        timezone_name=request.timezone,
        current_time_utc=request.current_time_utc,
    )

    return ExtractTasksResponse(
        proposals=result.proposals,
        warnings=result.warnings,
    )
