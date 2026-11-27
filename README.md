# SmartStudent AI — An Intelligent Student Task Management and Adaptive Academic Planning System

An AI-powered student productivity platform and Android application that helps university students manage academic tasks and deadlines, receive adaptive study schedules, and query uploaded course materials with grounded citations through a multi-agent AI system.

---

## 1. System Architecture & Team Responsibilities

SmartStudent AI is built around a strict separation of concerns across three layers:

```text
Android App (Kotlin / Compose)
        │
        ▼  REST API
Backend Service (FastAPI / PostgreSQL / MCP Server)
        │
        ├──► PostgreSQL Database (Tasks, Users, Proposals, Availability, Documents)
        │
        ▼  Internal Authenticated HTTP
AI Service (FastAPI / Ollama / Agents / MCP Client / RAG)
        │
        ├──► Local Ollama Runtime (qwen2.5:3b)
        └──► Backend MCP Server (POST /internal/v1/mcp — Read-Only Tools)
```

### Team Ownership
- **Android Application (`android/`):** Kotlin, Jetpack Compose, Retrofit, and `kotlinx.serialization`. Communicates exclusively with the backend REST API.
- **Backend & MCP Server (`backend/`):** FastAPI REST API, PostgreSQL persistence, JWT authentication, task/proposal CRUD, scheduling persistence, and the streamable HTTP MCP server.
- **AI Service (`ai-service/`):** Local LLM integration via Ollama, academic task proposal extraction, deterministic chat intent routing, bounded conversation history, read-only MCP client integration, study planning advice (`POST /internal/v1/plan-advice`, Sprint 3), and RAG document ingestion/Q&A (`POST /internal/v1/documents`, `POST /internal/v1/ask`, Sprint 4).

---

## 2. AI Service (`ai-service/`) — Sprint 2 Overview

### Core Capabilities Implemented
- **Local LLM Inference (`app/config.py`, `app/agents/task_extraction.py`):** Configurable Ollama integration defaulting to `qwen2.5:3b` (`OLLAMA_TIMEOUT_SECONDS=60`) designed for local hardware constraints (8 GB RAM / 4 GB VRAM).
- **Proposal-Only Task Extraction (`app/schemas/proposal.py`):** Extracts structured `TaskProposal` items (`Assignment`, `Exam`, `Project`, `Quiz`, `Presentation`, `Other`) with timezone-aware relative deadline resolution (`due_date` / `due_date_only` vs. `due_at`) and explicit `warnings`. Tasks are never auto-persisted without explicit student confirmation on the backend.
- **Gated Chat Orchestration (`app/agents/chat_orchestrator.py`):** Clause-level intent detection (`detect_chat_intents`) that distinguishes existing-task queries, new-task proposals, combined requests, and general messages—avoiding unnecessary LLM calls and preventing false-positive task proposals on passive academic statements or completed work.
- **Generated Chat Replies (`app/agents/chat_reply.py`):** General questions, study questions and greetings get the model's own plain-text answer (no Markdown, about 150 words, in the student's language). Task lists and task proposals keep exact template replies built from the backend's data. The model has no tools in a reply and is told never to claim it changed a task. All model calls of one message share a 65 s budget (`CHAT_TIME_BUDGET_SECONDS`), below the backend's 75 s.
- **Bounded Conversation History (`app/chat_history.py`):** Normalizes and caps history (latest 10 `user`/`assistant` messages, 2,000 characters per message, trailing duplicate removal) to resolve follow-up references in task extraction and in generated replies.
- **Read-Only MCP Client (`app/mcp/client.py`):** Connects to the backend's streamable HTTP MCP server (`POST /internal/v1/mcp`, `mcp==2.3.0`, `httpx2>=2.10.0`, `MCP_TIMEOUT_SECONDS=10`) to call `list_tasks` and `get_task` scoped strictly by `X-Student-ID` and `X-Timezone` headers.
- **Internal Security & Controlled Failures (`app/security.py`, `app/errors.py`):** Constant-time `X-Internal-API-Key` authentication, UUID/IANA timezone validation, and safe HTTP `503` responses (`OllamaUnavailableError`, `MCPUnavailableError`) without leaking internal details.

### Internal Endpoints (`ai-service`)
| Method | Path | Auth | Purpose |
|---|---|---|---|
| `GET` | `/health` | Public | Service health check |
| `POST` | `/internal/v1/extract-tasks` | `X-Internal-API-Key`, `X-Student-ID`, `X-Timezone` | Extract structured `TaskProposal` objects from a message |
| `POST` | `/internal/v1/chat` | `X-Internal-API-Key`, `X-Student-ID`, `X-Timezone` | Route chat requests across MCP task retrieval and proposal extraction |

---

## 3. Local Setup & Running (`ai-service`)

### Prerequisites
- Python **3.12+** with a virtual environment in `ai-service\.venv`:
  ```powershell
  cd ai-service
  python -m venv .venv
  .venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt
  ```
- [Ollama](https://ollama.com/) running locally with `qwen2.5:3b` pulled:
  ```powershell
  ollama pull qwen2.5:3b
  ```
- Local PostgreSQL service (for running `backend/` alongside `ai-service`)

### Environment Configuration
Copy `ai-service\.env.example` to `ai-service\.env` and configure the shared internal key:

```env
OLLAMA_BASE_URL=http://127.0.0.1:11434
OLLAMA_MODEL=qwen2.5:3b
OLLAMA_TIMEOUT_SECONDS=60
INTERNAL_API_KEY=your_shared_internal_api_key_here
BACKEND_MCP_URL=http://127.0.0.1:8000/internal/v1/mcp
MCP_TIMEOUT_SECONDS=10
CHAT_TIME_BUDGET_SECONDS=65
CHAT_REPLY_MIN_SECONDS=15
```

`INTERNAL_API_KEY` must be the same value as in `backend/.env`. Use `127.0.0.1`, not `localhost`: on Windows a connection to `localhost` tries IPv6 first, and each call can take about 2 s longer.

### Start the AI Service (PowerShell)
```powershell
cd ai-service
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001
```
The backend reaches it at `AI_SERVICE_URL=http://127.0.0.1:8001`.

### Run the AI Service Test Suite
```powershell
cd ai-service
.venv\Scripts\python.exe -m pytest
```
- **Sprint 2 Verification:** 326 automated tests across schema validation, internal authentication, intent detection, conversation history, MCP client transport/validation, failure paths, and live Ollama extraction. The 19 live tests (marked `ollama`) are skipped when Ollama or `qwen2.5:3b` isn't available; run only them with `pytest -m ollama`.
- **Integration Status:** Verified end-to-end through the backend (`POST /api/v1/chat/messages` → `/internal/v1/chat` → MCP `list_tasks`), including a non-empty task list.

---

## 4. Development Roadmap

- **Sprint 1 (Completed):** Hardware-constrained LLM evaluation (`docs/llm_comparison.md`), Ollama proof of concept (`docs/llm_proof_of_concept.md`), initial FastAPI service, and architecture design.
- **Sprint 2 (Completed):** Structured task proposals, gated chat intent orchestration, bounded history, internal authentication, read-only MCP client (`docs/mcp_integration_plan.md`), timeout/503 error isolation, generated chat replies, and 326 tests.
- **Sprint 3 (Planned):** Study Planning Advice (`POST /internal/v1/plan-advice`)—analyzing open tasks (`list_tasks`) and student availability (`get_availability`) to recommend task ordering, suggested study minutes, per-task rationales, and a plan summary while the backend's deterministic scheduler places sessions.
- **Sprint 4 (Planned):** RAG & Academic Document Intelligence (`docs/rag_pipeline.md`)—synchronous multipart ingestion (`POST /internal/v1/documents`, `DELETE /internal/v1/documents/{document_id}`) for PDF, DOCX, XLSX, and OCR/scanned files, local embeddings (`nomic-embed-text`), ChromaDB retrieval, and citation-backed Q&A (`POST /internal/v1/ask`) with deterministic `insufficient_evidence` handling.
- **Sprint 5 (Planned):** Full Multi-Agent Integration & Evaluation (`docs/agent_workflow.md`)—end-to-end agent handoffs, local hardware memory/latency optimization, accuracy/failure evaluation, and final demonstration.