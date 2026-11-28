import logging
from typing import Annotated

from fastapi import Depends, FastAPI, Request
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
from app.schemas.chat import ChatRequest, ChatResponse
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
