# SmartStudent AI — LLM Proof of Concept

## 1. Overview

The purpose of this proof of concept (completed in Sprint 1) is to verify whether a locally running Large Language Model (LLM) can understand student messages and extract academic tasks in a structured format.

The PoC demonstrated that Ollama running the Qwen 2.5 3B (`qwen2.5:3b`) model locally can extract academic tasks and explicit deadlines into structured Python objects across the tested scenarios.

## 2. Technology Stack

- **Programming Language:** Python 3.12.10
- **LLM Runtime:** Ollama (`http://localhost:11434`)
- **LLM Model:** Qwen 2.5 3B (`qwen2.5:3b`)
- **Data Validation:** Pydantic
- **Environment Configuration:** `python-dotenv`
- **Testing Framework:** `pytest`

## 3. Initial Proof-of-Concept Implementation (Sprint 1)

The initial proof of concept consisted of three main components:

### 3.1 Model Configuration (`app/config.py`)

Model connection settings are configurable through environment variables (loaded via `.env`), with `qwen2.5:3b` set as the default fallback in `app/config.py`:

- `OLLAMA_BASE_URL`: Configures the local Ollama server address (defaults to `http://localhost:11434`).
- `OLLAMA_MODEL`: Configures the active local model (defaults to `qwen2.5:3b`).

This allows the model and endpoint to be changed without modifying application code.

### 3.2 Task Schema (`app/schemas/task.py`)

Pydantic models defined the initial Sprint 1 structure of extracted academic tasks (`AcademicTask` and `TaskExtraction`):

- **Title:** A concise description of the academic task.
- **Deadline:** The task deadline (`YYYY-MM-DD`), if explicitly provided; otherwise `null`.
- **Category:** Restricted to `Assignment`, `Exam`, `Project`, `Quiz`, `Presentation`, or `Other`.
- **Priority:** `High`, `Medium`, or `Low` (defaulting to `Medium`).

The schema validates the model's JSON output and rejects unsupported categories or empty titles.

### 3.3 Initial Task Extraction Function (`app/agents/task_extraction.py`)

In the original Sprint 1 implementation, `extract_tasks` served as the initial proof-of-concept entry point, sending student messages to Ollama using structured JSON output (`format=TaskExtraction.model_json_schema()`) and `temperature=0`. (In Sprint 2, active API endpoints use `extract_task_proposals` and `ProposalResponse` instead.)

A system prompt instructed the model to:

- Identify explicitly mentioned academic tasks while ignoring personal activities.
- Extract task titles and categories.
- Identify deadlines only when explicitly stated, without inventing dates.
- Return an empty task list when no academic tasks are mentioned or when descriptions are too vague.

## 4. Initial Testing and Results (Sprint 1)

The Sprint 1 proof of concept was verified with `pytest`, covering:

- Extraction of multiple academic tasks.
- Extraction of tasks without specified deadlines.
- Recognition of different academic task categories.
- Handling of non-academic messages.
- Validation of task schemas and rejection of invalid categories.

**Sprint 1 milestone result:** 8 tests passed (alongside standalone verification via `ollama_smoke_test.py`).

## 5. Evolution into the Sprint 2 AI Service

Building on this proof of concept, Sprint 2 expanded the initial prototype into a hardened FastAPI AI service (`ai-service/`) with:

- **Proposal-Only Task Schemas (`app/schemas/proposal.py`):** Introduced `TaskProposal` and `ProposalResponse` (`due_date`, `due_date_only`, timezone-aware `due_at`, `priority`, `course`, `description`, and `warnings`) via `extract_task_proposals`, ensuring tasks are never auto-saved without explicit user confirmation.
- **Timezone & Relative Date Resolution (`app/schemas/common.py`):** Added backend-supplied `timezone` (IANA) and `current_time_utc` context so relative deadlines (e.g., *"tomorrow"*, *"next Friday"*) can be resolved against the student's local time.
- **Bounded Conversation History (`app/chat_history.py`):** Passed the latest 10 `user`/`assistant` messages (capped at 2,000 characters each) into `extract_task_proposals()` to support follow-up references.
- **Gated Chat Orchestration & MCP Retrieval (`app/agents/chat_orchestrator.py`, `app/mcp/client.py`):** Added clause-level intent routing and read-only task retrieval (`list_tasks`, `get_task`) over streamable HTTP MCP.
- **Timeout, Security & Failure Isolation (`app/security.py`, `app/errors.py`):** Added `OLLAMA_TIMEOUT_SECONDS` (60s), `MCP_TIMEOUT_SECONDS` (10s), `X-Internal-API-Key` / `X-Student-ID` authentication, and safe HTTP `503` error handling.
- **Expanded Regression Suite:** Expanded from the initial 8 proof-of-concept tests to 167 passing tests in the latest Sprint 2 `pytest` run across unit, schema, security, failure-path, and live Ollama extraction suites.

## 6. Conclusion

The proof of concept demonstrated that `qwen2.5:3b` running locally on Ollama can extract structured academic tasks without inventing missing details across the tested cases, though edge cases and ambiguous inputs still require validation and explicit user confirmation. In Sprint 2, this foundation was expanded into a hardened FastAPI service integrated with the backend's proposal and MCP architecture.