# SmartStudent AI — Agent Workflow Design

## 1. Overview

SmartStudent AI uses a modular, orchestrator-coordinated architecture to help university students manage academic tasks, understand course materials, and organize adaptive study schedules.

The AI service (`ai-service/`) sits behind the backend REST API (`Android App → Backend REST API → Python AI Service`) and coordinates specialized components through a central orchestrator.

### Implementation Status by Sprint
- **Sprint 2 (Implemented):** Deterministic intent detection and routing (`app/agents/chat_orchestrator.py`), natural-language task proposal extraction (`app/agents/task_extraction.py`), bounded conversation history (`app/chat_history.py`), read-only task retrieval via MCP (`app/mcp/client.py`), internal header authentication (`app/security.py`), and controlled upstream error handling (`app/errors.py`).
- **Sprint 3 (Implemented):** Study Planning Advice (`POST /internal/v1/plan-advice`, `app/agents/plan_advice.py`) providing task ordering, suggested study minutes, and per-task rationales while the backend handles slot scheduling; the chat's multi-agent workflow (`app/agents/workflow.py`, section 4.3) with a shared workflow state and the Task Agent → Planning Agent handoff for planning requests.
- **Sprint 4 (Implemented):** Document ingestion (`POST /internal/v1/documents`, `DELETE /internal/v1/documents/{document_id}`), grounded academic Q&A (`POST /internal/v1/ask`, `app/rag/qa.py`) and document-grounded chat with citations over PDF, DOCX, XLSX and images (OCR), plus task extraction from a document (`POST /internal/v1/extract-tasks` with `document_id`). Details: `docs/rag_pipeline.md`.
- **Sprint 5 (Planned):** Handoffs that combine documents with task extraction and planning in one message, and end-to-end evaluation.

## 2. Overall Architecture

The system contains the following components:

- **AI Orchestrator (`app/agents/chat_orchestrator.py`, `app/agents/workflow.py`):** Analyzes student messages and bounded conversation history, determines required operations (`retrieve_tasks`, `extract_tasks`, `change_tasks`, `plan_study`), hands a shared workflow state from agent to agent (Task Agent, Planning Agent, Reply Agent), and combines results into a structured `ChatResponse`.
- **Task Extraction Agent (`app/agents/task_extraction.py`):** Extracts structured academic task proposals (`TaskProposal`) and warnings from natural-language input using local Ollama inference (`qwen2.5:3b`) and backend-supplied timezone/UTC context.
- **MCP Client Layer (`app/mcp/client.py`):** Connects to the backend's streamable HTTP MCP server (`POST /internal/v1/mcp`) using read-only tools (`list_tasks`, `get_task`, `get_availability`) to fetch existing student tasks and free times.
- **Study Planning Agent (Implemented — Sprint 3, `app/agents/plan_advice.py`):** Advises on study prioritization (`POST /internal/v1/plan-advice`) by analyzing existing tasks (`list_tasks`) and student availability (`get_availability`) to return a recommended task order, suggested study minutes, per-task rationales, and an overall summary, while the backend's deterministic scheduler places the sessions and enforces rules.
- **Document Q&A & RAG Pipeline (Implemented — Sprint 4, `app/rag/`):** Ingests uploaded academic documents synchronously (`POST /internal/v1/documents`) and answers document-grounded questions (`POST /internal/v1/ask`) with structured citations. There is no separate Academic Assistant agent: `ask` is `app/rag/qa.py`, and in the chat the Reply Agent answers with the retrieved excerpts.

Agents do not call one another or access the backend database. All coordination flows through the orchestrator, which hands each agent the shared workflow state (section 4.3), and all persistence is owned by the backend.

## 3. Agent Responsibilities

### 3.1 Task Extraction Agent (Implemented — Sprint 2)

**Purpose:** Convert unstructured student messages into structured academic task proposals without automatically saving them.

**Responsibilities:**
- Identify clearly stated academic deliverables in student messages.
- Copy the student's own deadline words (e.g., "tomorrow", "next Friday", "December 5 at 23:00"); `app/agents/deadline_words.py` turns them into a date or an exact time in the student's IANA timezone, because qwen2.5:3b gets date arithmetic wrong. Words that are not in the message are ignored, so a deadline is never invented; unreadable ones leave the deadline empty with a warning. Priority comes only from explicit wording ("urgent", "not urgent").
- Extract concise titles, descriptions, courses, categories, priorities (`low`, `medium`, `high`), and deadlines (`due_date` for date-only deadlines with `due_date_only=True`, or timezone-aware ISO-8601 `due_at` for timed deadlines).
- Validate outputs against Pydantic `TaskProposal` and `ProposalResponse` schemas.
- Return an empty `proposals` list when no identifiable academic task is present.

**Input:** Student message, `timezone`, `current_time_utc`, and bounded conversation `history`.

**Output:** `ProposalResponse` (`proposals: list[TaskProposal]`, `warnings: list[str]`). The model writes only the proposals; every warning is made in code (an unreadable deadline or an unreadable proposal), because the model's own warnings were noise (*"The other tasks are not specified in the message"* next to a correct quiz proposal).

**Important rules:**
- **Proposal-only (no auto-persistence):** Extracted tasks are returned as proposals. A task is saved only after the student explicitly confirms it in the application via the backend's confirmation endpoint.
- **Never invent deadlines or details:** Use `null` when a deadline, course, or description is not stated.
- **Allowed categories:** Only `Assignment`, `Exam`, `Project`, `Quiz`, `Presentation`, and `Other` (the backend lower-cases them when it reads the AI service's answer).
- **Default priority:** Defaults to `medium` unless the student explicitly indicates higher or lower urgency.

### 3.2 Study Planning Agent (Implemented — Sprint 3)

**Purpose:** Advise on task prioritization, study effort allocation, and workload rationale so the backend can schedule concrete study sessions.

**Responsibilities:**
- Analyze existing open tasks, deadlines, priorities, and the student's free-time windows (`get_availability`).
- Recommend a prioritized task order, suggested study minutes per task, a short rationale for each task, and an overall plan summary via `POST /internal/v1/plan-advice`.
- Keep all calendar slot placement, overlap checks, and unscheduled-task rules in the backend's deterministic scheduler rather than asking the LLM to compute calendar slots.

**Input:** Planning parameters (`POST /internal/v1/plan-advice`), open tasks (via MCP `list_tasks`), and student availability windows (via MCP `get_availability`). In the chat, the open tasks are the ones the Task Agent handed on (section 4.3).

**Output:** Structured advice (`suggested order`, `minutes`, and `rationale` per task plus a `summary`) returned to the backend's scheduler, or shown in the chat as a suggested order.

**Important rules:**
- Do not invent task deadlines or availability.
- Do not compute final calendar time slots or modify backend database records directly; the backend schedules sessions and owns persistence.

### 3.3 Document Q&A & RAG Pipeline (Implemented — Sprint 4)

**Purpose:** Ingest uploaded course materials and answer academic questions grounded strictly in those documents.

**Responsibilities:**
- Accept synchronous multipart file uploads (`POST /internal/v1/documents`) for PDF, DOCX, XLSX, PNG and JPEG files (OCR for images; scanned PDF pages are not read), returning `200 {"page_count", "warnings"}` or `422 {"error_message"}`, and remove indexed chunks on `DELETE /internal/v1/documents/{document_id}`.
- Chunk and embed content using a configurable local embedding model (e.g., `nomic-embed-text`).
- Answer document questions via `POST /internal/v1/ask` (`{"status", "answer", "citations", "warnings"}`) with page/section/sheet citations. `status: "insufficient_evidence"` comes without an LLM call when no chunk is within `RETRIEVAL_MAX_DISTANCE`, and also when the model's quote is not really in the excerpts.
- In the chat, cite only the chunks the reply really draws from (`chunks_the_reply_uses` in `app/rag/qa.py`), so a general answer has no citations.

**Input:** Multipart file upload for ingestion (`POST /internal/v1/documents`), or student question, `document_ids`, and conversation context for Q&A (`POST /internal/v1/ask` and `POST /internal/v1/chat`).

**Output:** Ingestion metadata (`page_count`, `warnings`) or grounded answer with structured `status`, `citations`, and `warnings`.

**Important rules:**
- Ground `ask` answers strictly in the `document_ids` the backend sends (the student's ready documents); never attribute external or general knowledge to an uploaded student document.
- Automatic web-search citations are out of scope until a web-citation schema is agreed upon in the API contract.

## 4. AI Orchestrator

### 4.1 Sprint 2 Routing & Intent Detection

In Sprint 2, `app/agents/chat_orchestrator.py` uses deterministic, clause-level intent detection (`detect_chat_intents`) before making any upstream Ollama or MCP calls:

- **Task Retrieval (`retrieve_tasks`):** Triggered by query phrases asking about existing work (e.g., *"What tasks do I have?"*, *"Show my unfinished tasks"*, *"What is due?"*). Calls MCP `list_tasks` and formats the validated response via `format_task_list()`.
- **Task Proposal Extraction (`extract_tasks`):** Triggered only when a non-question clause names an actual deliverable (`TASK_NOUNS`) paired with an action/time/ownership signal (`WORK_VERBS`, `TIME_MARKERS`, `OWNERSHIP_SIGNALS`, `OUTSTANDING_MARKERS`), or an explicit creation cue (*"Can you add my exam to the list?"*), while filtering out past-tense completed work (*"I finished my assignment"*).
- **Follow-Up Detection:** Statements with follow-up references (*"The second one is due Friday"*) trigger extraction only if a prior **user** turn in the bounded history named an actual deliverable, preventing false positives from passive context (*"I study computer science"*).
- **Combined Intents:** A single message containing both a new task statement and a retrieval question (e.g., *"I have an exam next week. What other tasks do I have?"*) executes both retrieval and extraction.
- **Change / Delete Requests (`change_tasks`):** *"Delete my physics exam"*, *"move my exam to Friday"*, *"mark the essay as done"* get a fixed reply saying the student does this in the Tasks tab (edit, mark as done, delete). The AI has no tools that change tasks, so it never offers to; such a message is also never proposed as a new task.
- **General / Unmatched Messages:** Greetings, study questions and other messages without a task skip MCP and get a generated plain-text reply (`app/agents/chat_reply.py`), as do messages where extraction found no task. Questions about sports results and current events (*"who won the world cup 2022?"*, *"who is the current US president?"*) get a fixed reply that the assistant can't check them, without a model call (`asks_about_current_events`), because qwen2.5:3b answered them confidently and wrongly. Task lists and found proposals keep exact template replies built from the backend's data.

### 4.2 Conversation History Scope (Sprint 2)

Bounded conversation history (`app/chat_history.py`, capped at the latest 10 `user`/`assistant` messages and 2,000 characters per message, with trailing duplicate removal) is passed into `detect_chat_intents()` and `extract_task_proposals()` to resolve follow-up references, and into `generate_chat_reply()` so follow-up questions are answered in context.

Task lists in earlier assistant turns are rewritten as a short read-only note ("The app showed the student their saved tasks here, read only: …") before they reach the model. qwen2.5:3b otherwise copies the list's template: after "What tasks do I have?", a new task such as "The physics report is due Wednesday" was not extracted, and the generated reply claimed "Your task is updated". As a second safeguard, a generated reply that claims a task was saved, changed, moved or deleted is replaced by a fixed answer that points to suggestions and the Tasks tab (`claims_a_change()` in `app/agents/chat_reply.py`).

### 4.3 Multi-Agent Workflow (Implemented — Sprint 3)

`app/agents/workflow.py` runs every chat message as a stateful multi-step workflow in plain Python (no LangGraph dependency). The orchestrator (`run_chat_workflow`) detects the intents, then hands one `ChatWorkflowState` from agent to agent:

| Agent | Actions | Reads | Writes to the state |
|---|---|---|---|
| Task Agent | `list_tasks`, `extract`, `collect_open_tasks` | MCP `list_tasks`, Ollama (extraction) | `retrieved_tasks`, `extraction`, `open_tasks` |
| Planning Agent | `advise` | MCP `get_availability`, Ollama (plan advice) | `free_times`, `advice` |
| Reply Agent | `reply` | document chunks (`retrieve_relevant_chunks`, when `document_ids` are sent), Ollama (generated answer) | `document_chunks`, `reply`, `citations` |

```python
@dataclass
class ChatWorkflowState:
    request: ChatRequest          # message, history, timezone, current_time_utc
    student_id: str               # from the authenticated header, never the body
    intents: ChatIntents          # retrieve_tasks, extract_tasks, change_tasks, plan_study
    retrieved_tasks: dict         # Task Agent → content
    extraction: ProposalResponse  # Task Agent → content
    open_tasks: list[PlanTaskInput] | None  # Task Agent → Planning Agent (handoff)
    free_times: list[FreeTimeSlotInput]     # Planning Agent
    advice: PlanAdviceResponse | None       # Planning Agent → content
    reply: str | None             # Reply Agent → content
    document_chunks: list[RetrievedChunk]  # Reply Agent: excerpts the reply is written from
    citations: list[Citation]     # Reply Agent: only the chunks the reply uses
    steps: list[WorkflowStep]     # agent, action, outcome, seconds (logged, no student data)
```

**Planning handoff (`plan_study`):** explicit planning requests (*"Help me plan my week"*, *"Make me a study plan"*, *"What should I work on first?"*, *"Organize my revision"*) are detected by `asks_to_plan_study()`. The Task Agent reads the tasks over MCP, keeps the open ones in deadline order (at most 15) and hands them on; the Planning Agent reads the free times over MCP and asks the model for the same advice as `POST /internal/v1/plan-advice`, for the coming 7 days in the student's time zone. The chat shows the suggested order with deadlines, study time and the checked rationales, says that nothing was saved, and points to the app's Plan tab (New plan), where the backend's planner makes and saves the plan. *"I need to plan my presentation"* stays a task, and a planning clause is never extracted as a new task, while another clause of the same message still is (*"Help me plan my week. I have a quiz on Friday"*: the quiz becomes a proposal and is not in the order until it is confirmed).

**Failures and time:** all model calls of one message share `CHAT_TIME_BUDGET_SECONDS`. Without time left, or when Ollama fails during planning, the chat lists the open tasks in deadline order and says plainly that this is no advice. An MCP failure is a `503`, as for the task list. With no open tasks the model is not called.

Examples of multi-agent routing across Sprints 2–5:

| Student Request | Active Capabilities / Agents | Sprint |
|---|---|---|
| "What tasks do I have?" | Orchestrator → MCP `list_tasks` | Sprint 2 |
| "I have a Database project due December 4." | Orchestrator → Task Extraction Agent (`TaskProposal`) | Sprint 2 |
| "I have an exam next week. What other tasks do I have?" | Orchestrator → MCP `list_tasks` + Task Extraction Agent | Sprint 2 |
| "Organize a study plan for my upcoming exams." | Orchestrator → Task Agent (MCP `list_tasks`) → handoff → Study Planning Agent (MCP `get_availability`, Ollama) | Sprint 3 |
| "Help me plan my week. I have a quiz on Friday." | Orchestrator → Task Agent (extraction + open tasks) → handoff → Study Planning Agent | Sprint 3 |
| "What topics are on my database midterm syllabus?" | Orchestrator → Reply Agent (retrieved chunks, citations) | Sprint 4 |
| "I have an assignment due Friday. Explain the topics and plan my week." | Task Extraction + document-grounded reply + Study Planning | Sprint 5 (planned) |

## 5. Sprint 2 Execution Workflows

### 5.1 Task Proposal Workflow (Implemented)

**Student request:** *"I have a database assignment due on November 20, 2026."*

1. The backend calls `POST /internal/v1/chat` with `X-Internal-API-Key`, `X-Student-ID`, `X-Timezone`, and the request payload.
2. `require_internal_caller` authenticates the request and verifies `X-Student-ID` matches `student_id`.
3. `detect_chat_intents` identifies `extract_tasks=True` and `retrieve_tasks=False`.
4. `extract_task_proposals` calls Ollama (`qwen2.5:3b`) with the student's timezone, UTC timestamp, and bounded history.
5. The structured JSON output is validated into a `TaskProposal` (`category="Assignment"`, `due_date="2026-11-20"`, `due_date_only=True`, `priority="medium"`).
6. The AI service returns `ChatResponse` containing the summary text and `proposals=[...]`.
7. The backend stores the proposal temporarily (24 hours) and persists a task **only** if the student explicitly confirms it.

### 5.2 Task Retrieval Workflow (Implemented)

**Student request:** *"What tasks do I have?"*

1. `detect_chat_intents` identifies `retrieve_tasks=True` and `extract_tasks=False`.
2. `retrieve_tasks_if_needed` invokes `list_student_tasks` in `app/mcp/client.py`.
3. The MCP client opens a streamable HTTP session to `BACKEND_MCP_URL` (`POST /internal/v1/mcp`) forwarding `X-Internal-API-Key`, `X-Student-ID`, and `X-Timezone`.
4. The returned structured payload is validated (`validate_task_list`) and formatted into a readable list (`format_task_list`).
5. If MCP fails, times out, or returns malformed data, `MCPUnavailableError` is raised and mapped to a safe HTTP `503` response rather than falsely reporting an empty task list.

## 6. MCP Integration Architecture

The AI service acts strictly as an **MCP client** (`mcp==2.3.0` over `httpx2` streamable HTTP); the backend owns and exposes the MCP server at `/internal/v1/mcp`.

### 6.1 Current Read-Only MCP Tools (Available on `main`)

| Tool | Arguments | Purpose |
|---|---|---|
| `list_tasks` | `status?`, `course?`, `limit?` | Retrieve the authenticated student's existing tasks and total count |
| `get_task` | `task_id` | Retrieve details for a single task belonging to the authenticated student |
| `get_availability` | — | Retrieve the authenticated student's local `HH:MM` free-time windows (`uses_default` when unset). In the AI client's `ALLOWED_TOOLS` since Sprint 3 (plan advice and the chat's Planning Agent) |
| `list_documents` | — | Backend tool (Sprint 4) listing the student's document metadata. Not in the AI client's `ALLOWED_TOOLS`: the AI service does not call it, because the backend sends the document list with each request |

- **Security isolation:** Student identity is passed exclusively via authenticated HTTP headers (`X-Student-ID`), never as an LLM-controlled tool argument, preventing prompt injection from accessing another student's data.
- **No write tools:** Task creation, updates, and deletion are not exposed as write MCP tools; new tasks use the proposal-and-confirmation flow through the backend REST API.

### 6.2 Backend / AI Service Interfaces (Sprints 3–4, implemented)

In Sprints 3 and 4, study planning advice (`POST /internal/v1/plan-advice`) and document ingestion/Q&A (`POST /internal/v1/documents`, `DELETE /internal/v1/documents/{document_id}`, `POST /internal/v1/ask`) follow the same separation of concerns: the AI service returns structured advice and document-grounded answers, while the backend enforces scheduling rules and owns PostgreSQL persistence.

## 7. Reliability & Error Handling

- **Upstream Isolation:** Failures in Ollama (`OllamaUnavailableError`) or the backend MCP server (`MCPUnavailableError`) are caught by FastAPI's `UpstreamServiceError` handler and returned as controlled HTTP `503` responses with safe, student-facing messages.
- **No Secret or PII Leakage:** Logs record only exception types and HTTP status codes—never API keys, student messages, or raw model outputs.
- **Hardware-Conscious Design:** Local inference targets `qwen2.5:3b` via Ollama with bounded timeouts (`OLLAMA_TIMEOUT_SECONDS=60`, `MCP_TIMEOUT_SECONDS=10`) and lightweight deterministic intent gating so task-list questions avoid LLM calls. All model calls of one chat message share `CHAT_TIME_BUDGET_SECONDS=65`, below the backend's 75 s.