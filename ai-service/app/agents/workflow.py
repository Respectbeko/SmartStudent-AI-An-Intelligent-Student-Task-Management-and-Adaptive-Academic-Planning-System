"""Sprint 3: the chat workflow, with agents that hand work to each other.

One chat message runs through a small multi-agent workflow. The
orchestrator (`run_chat_workflow`) reads the intents of the message and
hands the shared `ChatWorkflowState` from agent to agent:

- the **Task Agent** reads the student's tasks over MCP (`list_tasks`) and
  extracts new task proposals from the message;
- the **Planning Agent** reads the student's free times over MCP
  (`get_availability`) and asks the model in which order to work on the open
  tasks (the same advice as `POST /internal/v1/plan-advice`);
- the **Reply Agent** writes the model's own answer when no other agent had
  anything to say.

A request such as "help me plan my week" is the handoff: the Task Agent
collects the open tasks into the state, then the Planning Agent advises on
exactly those tasks. Every step is recorded in the state and logged (agent,
action, outcome and time, never student data), and all model calls of one
message share the chat time budget.

What the workflow returns is only text and task proposals, as before: the
AI proposes, the student decides. A study plan is made and saved by the
backend's planner, when the student creates one in the app's Plan tab.
"""

import inspect
import logging
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Awaitable, Callable
from zoneinfo import ZoneInfo

from starlette.concurrency import run_in_threadpool

from app import config
from app.agents import plan_advice
from app.agents.chat_orchestrator import (
    CHANGE_TASKS_REPLY,
    ChatIntents,
    detect_chat_intents,
    format_task_list,
)
from app.errors import OllamaUnavailableError
from app.rag import qa
from app.rag.retriever import RetrievedChunk, retrieve_relevant_chunks
from app.schemas.chat import ChatRequest, ChatResponse
from app.schemas.plan_advice import (
    FreeTimeSlotInput,
    PlanAdviceRequest,
    PlanAdviceResponse,
    PlanTaskInput,
)
from app.schemas.documents import Citation
from app.schemas.proposal import ProposalResponse


logger = logging.getLogger(__name__)

# The chat plans the coming week, like the app's default new plan.
PLAN_DAYS = 7

# A bounded list keeps the advice within the chat's time budget; the
# student is told when only the first ones by deadline were planned.
PLAN_TASKS_MAX = 15

NO_TIME_FOR_REPLY = (
    "I couldn't find a task to suggest in your message. If you meant a new "
    "task, please add what it is and when it's due; for a question, "
    "please ask it again."
)

NOTHING_TO_PLAN = (
    "You have no unfinished tasks to plan. Add them in the Tasks tab, or "
    "describe them here, and I can suggest where to start."
)

PLAN_INTRO = (
    "Here's the order I suggest for your unfinished tasks over the next "
    f"{PLAN_DAYS} days:"
)

PLAN_FALLBACK_INTRO = (
    "I couldn't work out planning advice right now, so here are your "
    "unfinished tasks in deadline order:"
)

PLAN_OUTRO = (
    "This is only a suggestion, and nothing was saved. To get study "
    "sessions in your calendar, open the Plan tab and tap New plan."
)

NEW_TASKS_NOT_PLANNED = (
    "The new tasks above aren't in this order yet: they join your plans "
    "once you confirm them."
)


@dataclass
class WorkflowStep:
    """One agent action, for the logs: no student data."""

    agent: str
    action: str
    outcome: str
    seconds: float


@dataclass
class ChatWorkflowState:
    """What the agents of one chat message share and hand on."""

    request: ChatRequest
    student_id: str
    started: float = field(default_factory=time.monotonic)
    intents: ChatIntents = field(default_factory=ChatIntents)
    # Task Agent → content: the task list the student asked for.
    retrieved_tasks: dict = field(default_factory=dict)
    # Task Agent → content: new task proposals from the message.
    extraction: ProposalResponse = field(default_factory=ProposalResponse)
    # Task Agent → Planning Agent: the open tasks to advise on.
    open_tasks: list[PlanTaskInput] | None = None
    open_tasks_cut: bool = False
    # Planning Agent → content.
    free_times: list[FreeTimeSlotInput] = field(default_factory=list)
    advice: PlanAdviceResponse | None = None
    reply: str | None = None
    # Reply Agent → citations: what the answer rests on (Sprint 4).
    citations: list[Citation] = field(default_factory=list)
    document_chunks: list[RetrievedChunk] = field(default_factory=list)
    steps: list[WorkflowStep] = field(default_factory=list)

    def remaining(self) -> float:
        """Seconds left of the chat's time budget."""

        return config.CHAT_TIME_BUDGET_SECONDS - (
            time.monotonic() - self.started
        )

    def record(
        self, agent: str, action: str, outcome: str, since: float
    ) -> None:
        self.steps.append(
            WorkflowStep(
                agent=agent,
                action=action,
                outcome=outcome,
                seconds=round(time.monotonic() - since, 2),
            )
        )


# The callables are passed in by the endpoint, so each agent can be tested
# (and replaced) on its own.
RetrieveTasks = Callable[..., Awaitable[dict]]
ExtractTasks = Callable[..., ProposalResponse]
GenerateReply = Callable[..., str]
AdvisePlan = Callable[..., PlanAdviceResponse]


class TaskAgent:
    """Reads and extracts tasks. It never changes one."""

    name = "task_agent"

    def __init__(self, retrieve: RetrieveTasks, extract: ExtractTasks):
        self._retrieve = retrieve
        self._extract = extract

    async def list_tasks(self, state: ChatWorkflowState) -> None:
        since = time.monotonic()
        request = state.request

        state.retrieved_tasks = await self._retrieve(
            message=request.message,
            student_id=state.student_id,
            timezone=request.timezone,
            history=request.history,
            intents=state.intents,
        )
        state.record(self.name, "list_tasks", "ok", since)

    async def extract(self, state: ChatWorkflowState) -> None:
        since = time.monotonic()
        request = state.request

        state.extraction = await run_in_threadpool(
            self._extract,
            student_text=request.message,
            timezone_name=request.timezone,
            current_time_utc=request.current_time_utc,
            history=request.history,
        )
        state.record(
            self.name,
            "extract",
            f"{len(state.extraction.proposals)} proposal(s)",
            since,
        )

    async def collect_open_tasks(self, state: ChatWorkflowState) -> None:
        """The open tasks for the Planning Agent: the handoff."""

        since = time.monotonic()
        request = state.request

        payload = await plan_advice.list_student_tasks(
            student_id=state.student_id,
            timezone=request.timezone,
        )
        tasks = plan_advice.deterministic_order(
            plan_advice.open_tasks(plan_advice.tasks_from_mcp(payload))
        )

        state.open_tasks = tasks[:PLAN_TASKS_MAX]
        state.open_tasks_cut = len(tasks) > PLAN_TASKS_MAX
        state.record(
            self.name,
            "collect_open_tasks",
            f"{len(state.open_tasks)} task(s), handed to planning_agent",
            since,
        )


class PlanningAgent:
    """Advises on the order of the open tasks the Task Agent handed on."""

    name = "planning_agent"

    def __init__(self, advise: AdvisePlan):
        self._advise = advise

    async def advise(self, state: ChatWorkflowState) -> None:
        since = time.monotonic()
        request = state.request
        tasks = state.open_tasks or []

        if not tasks:
            state.advice = PlanAdviceResponse(tasks=[])
            state.record(self.name, "advise", "nothing to plan", since)
            return

        zone = ZoneInfo(request.timezone)
        today = _local_today(request.current_time_utc, zone)
        plan_request = PlanAdviceRequest(
            student_id=state.student_id,
            timezone=request.timezone,
            current_time_utc=request.current_time_utc,
            start_date=today,
            end_date=today + timedelta(days=PLAN_DAYS - 1),
            daily_study_minutes=None,
            free_times=None,
            tasks=tasks,
        )

        # Free times come over MCP (get_availability); the tasks are the
        # ones handed on, so they are not read twice.
        state.free_times, _ = await plan_advice.resolve_planning_inputs(
            plan_request, state.student_id
        )

        remaining = state.remaining()

        if remaining < config.CHAT_REPLY_MIN_SECONDS:
            state.record(self.name, "advise", "no time left", since)
            return

        try:
            state.advice = await run_in_threadpool(
                self._advise,
                request=plan_request,
                free_times=state.free_times,
                tasks=tasks,
                timeout=min(remaining, config.PLAN_ADVICE_TIMEOUT_SECONDS),
            )
        except OllamaUnavailableError:
            # The student still gets the tasks in deadline order, said
            # plainly to be no advice.
            state.record(self.name, "advise", "model unavailable", since)
            return

        state.record(
            self.name, "advise", f"{len(state.advice.tasks)} task(s)", since
        )


class ReplyAgent:
    """The model's own answer to a question or small talk.

    With documents in play the answer is grounded in the chunks that match
    the message, and the citations are those chunks.
    """

    name = "reply_agent"

    def __init__(self, generate: GenerateReply):
        self._generate = generate

    async def _ground_in_documents(self, state: ChatWorkflowState) -> None:
        """The chunks of the named documents that the message is about.

        Embedding the message comes out of the chat's time budget, and
        leaves at least CHAT_REPLY_MIN_SECONDS for the reply itself.
        """

        if state.document_chunks:
            return

        state.document_chunks = await run_in_threadpool(
            retrieve_relevant_chunks,
            student_id=state.student_id,
            query=state.request.message,
            document_ids=state.request.document_ids,
            timeout=state.remaining() - config.CHAT_REPLY_MIN_SECONDS,
        )

    def _arguments(
        self, state: ChatWorkflowState, timeout: float
    ) -> dict:
        """The call the reply generator takes, with the chunks if it wants
        them: every generator can still be a five-argument double."""

        request = state.request
        arguments = {
            "message": request.message,
            "history": request.history,
            "timezone_name": request.timezone,
            "current_time_utc": request.current_time_utc,
            "timeout": timeout,
        }

        if state.document_chunks and self._accepts_chunks():
            arguments["document_chunks"] = state.document_chunks

        return arguments

    def _accepts_chunks(self) -> bool:
        """Whether the reply generator takes the chunks.

        A named parameter or a `**kwargs` takes them; a five-argument double
        keeps working unchanged, so nothing that isn't document-aware is
        ever called with an argument it doesn't expect.
        """

        try:
            parameters = inspect.signature(self._generate).parameters
        except (TypeError, ValueError):
            return False

        if not parameters:
            return False

        return any(
            name == "document_chunks"
            or parameter.kind is inspect.Parameter.VAR_KEYWORD
            for name, parameter in parameters.items()
        )

    async def reply(self, state: ChatWorkflowState) -> None:
        since = time.monotonic()
        request = state.request
        remaining = state.remaining()

        if remaining < config.CHAT_REPLY_MIN_SECONDS:
            state.reply = NO_TIME_FOR_REPLY
            state.record(self.name, "reply", "no time left", since)
            return

        if request.document_ids:
            await self._ground_in_documents(state)
            # The search took part of the budget.
            remaining = state.remaining()

            if remaining < config.CHAT_REPLY_MIN_SECONDS:
                state.reply = NO_TIME_FOR_REPLY
                state.record(self.name, "reply", "no time left", since)
                return

        state.reply = await run_in_threadpool(
            self._generate,
            **self._arguments(state, min(remaining, config.OLLAMA_TIMEOUT_SECONDS)),
        )

        # Citations are the chunks the answer rests on; an answer that says
        # the documents don't hold the answer rests on nothing, and neither
        # does one the model wrote from its own knowledge.
        if state.document_chunks and not qa.admits_absent(state.reply):
            state.citations = qa.citations_from_chunks(
                qa.chunks_the_reply_uses(state.reply, state.document_chunks)
            )

        state.record(
            self.name,
            "reply",
            f"grounded in {len(state.document_chunks)} chunk(s)"
            if state.document_chunks
            else "ok",
            since,
        )


def _local_today(current_time_utc: str, zone: ZoneInfo) -> date:
    now = datetime.fromisoformat(current_time_utc.replace("Z", "+00:00"))
    return now.astimezone(zone).date()


def _due_text(task: PlanTaskInput, zone: ZoneInfo) -> str:
    """The deadline as the task list shows it, in the student's zone."""

    zone_label = " UTC" if zone.key == "UTC" else ""

    try:
        if task.due_date_only and task.due_date:
            day = date.fromisoformat(task.due_date)
            return f"due {day.strftime('%b %d, %Y')}"

        if task.due_at:
            moment = datetime.fromisoformat(
                task.due_at.replace("Z", "+00:00")
            ).astimezone(zone)
            return f"due {moment.strftime('%b %d, %Y %H:%M')}{zone_label}"

        if task.due_date:
            day = date.fromisoformat(task.due_date)
            return f"due {day.strftime('%b %d, %Y')}"
    except ValueError:
        return "deadline unreadable"

    return "no deadline"


def _study_time(minutes: int) -> str:
    hours, rest = divmod(minutes, 60)

    if hours and rest:
        return f"about {hours} h {rest} min"

    if hours:
        return f"about {hours} h"

    return f"about {rest} min"


def format_plan(state: ChatWorkflowState) -> str:
    """The Planning Agent's advice (or the deadline order) as chat text."""

    tasks = state.open_tasks or []

    if not tasks:
        return NOTHING_TO_PLAN

    zone = ZoneInfo(state.request.timezone)
    by_id = {task.id: task for task in tasks}
    advice = state.advice

    if advice is not None and advice.tasks:
        lines = [PLAN_INTRO]
        entries = [
            (by_id[item.task_id], item.minutes, item.rationale)
            for item in advice.tasks
            if item.task_id in by_id
        ]
    else:
        lines = [PLAN_FALLBACK_INTRO]
        entries = [
            (task, task.estimated_minutes, None)
            for task in plan_advice.deterministic_order(tasks)
        ]

    for number, (task, minutes, rationale) in enumerate(entries, start=1):
        title = " ".join(task.title.split())
        line = f"{number}. {title} ({_due_text(task, zone)}"

        if minutes:
            line += f", {_study_time(minutes)} of study"

        line += ")"

        if rationale:
            line += f": {rationale.rstrip('.')}."

        lines.append(line)

    if state.open_tasks_cut:
        lines.append(
            f"Only your first {PLAN_TASKS_MAX} unfinished tasks by "
            "deadline are listed."
        )

    if advice is not None and advice.tasks and advice.summary:
        lines.append(advice.summary)

    if state.extraction.proposals:
        lines.append(NEW_TASKS_NOT_PLANNED)

    lines.append(PLAN_OUTRO)

    return "\n".join(lines)


async def run_chat_workflow(
    state: ChatWorkflowState,
    task_agent: TaskAgent,
    planning_agent: PlanningAgent,
    reply_agent: ReplyAgent,
) -> ChatResponse:
    """The orchestrator: route the message and hand the state on."""

    request = state.request
    state.intents = detect_chat_intents(
        request.message, history=request.history
    )
    intents = state.intents

    if intents.retrieve_tasks:
        await task_agent.list_tasks(state)

    if intents.extract_tasks:
        await task_agent.extract(state)

    if intents.plan_study:
        await task_agent.collect_open_tasks(state)
        await planning_agent.advise(state)

    content_parts: list[str] = []

    if state.retrieved_tasks:
        content_parts.append(
            format_task_list(state.retrieved_tasks, timezone=request.timezone)
        )

    # Change and delete requests: the student does them in the app.
    if intents.change_tasks:
        content_parts.append(CHANGE_TASKS_REPLY)

    if state.extraction.proposals:
        titles = ", ".join(
            proposal.title for proposal in state.extraction.proposals
        )
        content_parts.append(
            f"I identified {len(state.extraction.proposals)} potential "
            f"academic task(s): {titles}. Please review the proposals."
        )

    if intents.plan_study:
        content_parts.append(format_plan(state))

    if not content_parts:
        # Nothing to list, plan or propose: a question or small talk (also
        # "Explain how to write a lab report", which looked like a task).
        await reply_agent.reply(state)
        content_parts.append(state.reply or NO_TIME_FOR_REPLY)
    elif (
        request.document_ids
        and not state.extraction.proposals
        and not intents.plan_study
    ):
        # Documents are in play and the message is not a new task or a plan:
        # "What tasks are in this syllabus?" is answered from them, after
        # whatever the other agents had to say.
        await reply_agent.reply(state)
        if state.reply and state.reply != NO_TIME_FOR_REPLY:
            content_parts.append(state.reply)

    logger.info(
        "Chat workflow: %s",
        " -> ".join(
            f"{step.agent}.{step.action} ({step.outcome}, {step.seconds}s)"
            for step in state.steps
        )
        or "no agent call",
    )

    return ChatResponse(
        content="\n\n".join(content_parts),
        proposals=state.extraction.proposals,
        citations=state.citations,
        warnings=state.extraction.warnings,
    )
