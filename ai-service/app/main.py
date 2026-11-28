import logging
import time
from typing import Annotated

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from app.agents.chat_orchestrator import (
    CHANGE_TASKS_REPLY,
    detect_chat_intents,
    format_task_list,
    retrieve_tasks_if_needed,
)
from app import config
from app.agents.chat_reply import generate_chat_reply
from app.agents.plan_advice import (
    resolve_planning_inputs,
    run_plan_advice_llm,
)
from app.agents.task_extraction import extract_task_proposals
from app.errors import UpstreamServiceError
from app.schemas.chat import ChatRequest, ChatResponse
from app.schemas.extraction import ExtractTasksRequest, ExtractTasksResponse
from app.schemas.plan_advice import PlanAdviceRequest, PlanAdviceResponse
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


NO_TIME_FOR_REPLY = (
    "I couldn't find a task to suggest in your message. If you meant a new "
    "task, please add what it is and when it's due; for a question, "
    "please ask it again."
)


@app.get("/health")
def health_check():
    return {"status": "healthy"}


@app.post("/internal/v1/chat", response_model=ChatResponse)
async def chat(
    request: ChatRequest,
    caller: Annotated[InternalCaller, Depends(require_internal_caller)],
) -> ChatResponse:
    """Answer a chat message.

    A request for the task list is answered from MCP, a described task as a
    proposal (both as template text, so the backend's data is shown
    exactly). Anything else, such as a general study question, gets the
    model's own answer.
    """

    started = time.monotonic()

    # Identity comes from the authenticated header, never from the body.
    caller.verify_student(request.student_id)

    # Decide once whether this message asks for existing tasks, describes a
    # possible new task, or both. Greetings and general questions do
    # neither; they get a generated answer below.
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
        content_parts.append(
            format_task_list(retrieved_tasks, timezone=request.timezone)
        )

    # Change and delete requests: the student does them in the app.
    if intents.change_tasks:
        content_parts.append(CHANGE_TASKS_REPLY)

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
        # Nothing to list and no task found: a question or small talk
        # (also "Explain how to write a lab report", which looked like a
        # task). Both model calls together must stay within the budget.
        remaining = config.CHAT_TIME_BUDGET_SECONDS - (
            time.monotonic() - started
        )

        if remaining >= config.CHAT_REPLY_MIN_SECONDS:
            content = await run_in_threadpool(
                generate_chat_reply,
                message=request.message,
                history=request.history,
                timezone_name=request.timezone,
                current_time_utc=request.current_time_utc,
                timeout=min(remaining, config.OLLAMA_TIMEOUT_SECONDS),
            )
        else:
            content = NO_TIME_FOR_REPLY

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
