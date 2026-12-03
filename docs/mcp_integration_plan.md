# SmartStudent AI — MCP Integration Plan

## 1. Purpose and Architecture

SmartStudent AI uses the Model Context Protocol (MCP) to let the Python AI service (`ai-service/`) read authenticated student context from the FastAPI backend (`backend/`).

- **AI service (MCP client — `app/mcp/client.py`):** Connects to the backend's streamable HTTP MCP endpoint (`POST /internal/v1/mcp`) using `mcp==2.3.0` and `httpx2>=2.10.0`, forwards trusted authentication/timezone headers, invokes allowed read-only tools, validates structured responses, and maps transport or validation failures to safe HTTP `503` errors (`MCPUnavailableError`).
- **Backend (MCP server — `backend/app/routers/mcp_server.py`):** Exposes read-only MCP tools over stateless streamable HTTP, authenticates internal callers, scopes queries to the authenticated student, and returns structured JSON results.

## 2. Implemented MCP Contract (Issue #9, Sprints 2–4)

During Sprint 2 integration, the AI-service and backend teams finalized a **read-only** MCP contract for task retrieval rather than exposing write/mutation tools over MCP:

| Tool | Arguments | Purpose | Current Status |
|---|---|---|---|
| `list_tasks` | `status?`, `course?`, `limit?` (default `100`) | Retrieve the authenticated student's tasks (soonest deadline first) plus `total` | Implemented in `app/mcp/client.py`; unit-tested; verified end-to-end with the live backend |
| `get_task` | `task_id` | Retrieve a single task belonging to the authenticated student | Implemented in `app/mcp/client.py` (`get_student_task`); unit-tested |
| `get_availability` | — | Retrieve the authenticated student's local `HH:MM` free-time windows (`uses_default` when none are set) | Implemented (Sprint 3) in `app/mcp/client.py` (`get_student_availability`); used by plan advice and the chat's Planning Agent |
| `list_documents` | — | The student's document metadata (Sprint 4) | Backend tool only: not in the AI client's `ALLOWED_TOOLS`, because the backend sends the `document_ids` with each request |

### Architectural Separation: Read-Only MCP vs. Proposals
- **No write MCP tools:** `create_task`, `update_task`, and `delete_task` are intentionally not exposed as MCP tools.
- **Task creation:** New tasks are extracted by the AI service as structured `TaskProposal` objects (`POST /internal/v1/extract-tasks` or `POST /internal/v1/chat`), stored temporarily by the backend (24 hours), and persisted in PostgreSQL only when the student explicitly confirms them via `POST /api/v1/tasks/proposals/confirm`.
- **Task updates/deletions:** Suggested in assistant reply text rather than executed directly by the model.

## 3. Shared Rules & Security Contract

### 3.1 Identity, Headers, and Security

Every MCP request sets authentication and student context strictly in code (`_build_headers` in `app/mcp/client.py`) from the backend's incoming HTTP headers—never from model-generated tool arguments:

- `X-Internal-API-Key`: Required shared secret; missing or invalid keys are rejected with `401` before any tool runs.
- `X-Student-ID`: Required student UUID; malformed UUIDs return `400` and unknown students return a tool error.
- `X-Timezone`: Student's IANA time zone name (e.g., `Europe/Istanbul`), forwarded from the backend request.

Because no MCP tool accepts a `student_id` argument, prompt injection cannot make the LLM query another student's records. Only tools in `ALLOWED_TOOLS` (`{"list_tasks", "get_task", "get_availability"}`; `get_availability` was added in Sprint 3) are permitted by the client.

### 3.2 Dates, Times, and Timezones

- Date-only deadlines use `YYYY-MM-DD` (`due_date_only=True`, `due_date` set).
- Timed deadlines use timezone-aware ISO-8601 timestamps (`due_at`).
- Backend task enums are lowercase (`status`: `todo | in_progress | done`; `priority`: `low | medium | high`; `category`: `assignment | exam | project | quiz | presentation | other`).

### 3.3 Responses, Validation, and Error Handling

- **Strict response validation:** `validate_task_list()` checks that `result.structured_content` is a dict containing a valid `tasks` list (where each task is a dict with a non-empty string `title`) and a non-negative integer `total`.
- **Malformed responses are errors, not empty lists:** If MCP is unreachable, times out (`MCP_TIMEOUT_SECONDS=10`), fails session initialization, sets `result.is_error=True`, or returns missing/malformed `structured_content`, the client raises `MCPUnavailableError`. FastAPI maps this to a safe HTTP `503` response without leaking internal tool error messages or headers.
- **Empty valid list:** Only a valid `{"tasks": [], "total": 0}` response formats as `"You currently have no tasks."`.

## 4. Implemented Sprint 2 Tool Specifications

### 4.1 `list_tasks` (`list_student_tasks`)

**Purpose:** Retrieve the authenticated student's tasks for chat queries (e.g., *"What tasks do I have?"*, *"Show my unfinished tasks"*).

**Arguments:**

| Field | Type | Required | Notes |
|---|---|---:|---|
| `status` | string or null | No | Optional backend status filter (`todo`, `in_progress`, `done`) |
| `course` | string or null | No | Optional course filter |
| `limit` | integer | No | Maximum tasks to return (defaults to `100` in `list_student_tasks`) |

**Expected `structured_content` shape:**
```json
{
  "tasks": [
    {
      "id": "uuid",
      "title": "Computer Networks Term Project",
      "category": "project",
      "status": "todo",
      "priority": "medium",
      "due_date": "2026-12-04",
      "due_date_only": true,
      "due_at": "2026-12-04T20:59:00Z"
    }
  ],
  "total": 1
}
```

### 4.2 `get_task` (`get_student_task`)

**Purpose:** Retrieve a single task by `task_id` for the authenticated student. Another student's task ID or an unknown ID returns a tool error, which `get_student_task` maps to `MCPUnavailableError`.

**Arguments:**

| Field | Type | Required | Notes |
|---|---|---:|---|
| `task_id` | string | Yes | Unique task identifier |

## 5. Sprint 3–4 Capabilities & Internal Interfaces (implemented)

The following capabilities were built to the agreed Sprint 3 and Sprint 4 backend/AI contracts:

- **Sprint 3 — Study Planning Advice (`POST /internal/v1/plan-advice`):**
  - **Reading availability (`get_availability`):** The backend's read-only MCP tool returns local `HH:MM` free-time windows and `uses_default` when none are configured. The AI service reads it through `get_student_availability` when the backend sends no `free_times`, and in the chat's planning handoff.
  - **AI advises, backend schedules:** Instead of the AI service generating calendar slots directly, `POST /internal/v1/plan-advice` returns a suggested task order, recommended study minutes, and a rationale per task plus an overall summary. The backend's deterministic scheduler places the sessions into available windows and enforces scheduling rules.
- **Sprint 4 — Document Ingestion & Grounded Q&A:**
  - **Synchronous document ingestion (`POST /internal/v1/documents`, `DELETE /internal/v1/documents/{document_id}`):** The backend sends uploaded files directly via `multipart/form-data` and reads `200 {"page_count", "warnings"}` or `422 {"error_message"}` synchronously (no async callbacks), removing indexed vectors on `DELETE`.
  - **Document metadata (`list_documents`):** A read-only backend MCP tool, scoped to `X-Student-ID` like the others, returning the student's own document metadata (id, filename, `content_type`, `status`, `page_count`, `uploaded_at`). No tool returns file content. The AI service does not call it (not in `ALLOWED_TOOLS`).
  - **Citation-grounded Q&A (`POST /internal/v1/ask`):** Dedicated endpoint returning `{"status", "answer", "citations", "warnings"}` (`"insufficient_evidence"` when no chunk is close enough or the model's quote is not in the excerpts), while `POST /internal/v1/chat` keeps `document_ids` and `citations` as defined in the contract (citations only for the chunks the reply uses). Details: `docs/rag_pipeline.md`.

## 6. Verification Status (Sprints 2–4)

- **Unit & Failure-Path Tested (`pytest`):** Covered by `tests/test_mcp_client.py`, `tests/test_task_list_retrieval.py`, `tests/test_chat_orchestrator.py`, `tests/test_internal_auth.py`, `tests/test_plan_advice.py` and `tests/test_agent_workflow.py` (availability and the planning handoff) (including real `httpx2.AsyncClient` construction, timeout handling, malformed payload rejection, and timezone header forwarding).
- **Verified End-to-End:** Empty and non-empty task lists retrieved through the live backend (`POST /api/v1/chat/messages` on `:8000` → `/internal/v1/chat` on `:8001` → MCP `list_tasks`), including timed deadlines shown in the student's time zone and done tasks left out of "unfinished tasks". On 2026-11-29 the app on the emulator passed an end-to-end run against the real backend and AI service.