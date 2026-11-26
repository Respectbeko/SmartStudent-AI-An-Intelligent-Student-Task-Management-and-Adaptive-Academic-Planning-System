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
- **AI Service (`ai-service/`):** Local LLM integration via Ollama, academic task proposal extraction, deterministic chat intent routing, bounded conversation history, read-only MCP client integration, adaptive study planning (Sprint 3), and RAG document intelligence (Sprint 4).

---

## 2. AI Service (`ai-service/`) — Sprint 2 Overview

### Core Capabilities Implemented
- **Local LLM Inference (`app/config.py`, `app/agents/task_extraction.py`):** Configurable Ollama integration defaulting to `qwen2.5:3b` (`OLLAMA_TIMEOUT_SECONDS=60`) designed for local hardware constraints (8 GB RAM / 4 GB VRAM).
- **Proposal-Only Task Extraction (`app/schemas/proposal.py`):** Extracts structured `TaskProposal` items (`Assignment`, `Exam`, `Project`, `Quiz`, `Presentation`, `Other`) with timezone-aware relative deadline resolution (`due_date` / `due_date_only` vs. `due_at`) and explicit `warnings`. Tasks are never auto-persisted without explicit student confirmation on the backend.
- **Gated Chat Orchestration (`app/agents/chat_orchestrator.py`):** Clause-level intent detection (`detect_chat_intents`) that distinguishes existing-task queries, new-task proposals, combined requests, and general messages—avoiding unnecessary LLM calls and preventing false-positive task proposals on passive academic statements or completed work.
- **Bounded Conversation History (`app/chat_history.py`):** Normalizes and caps history (latest 10 `user`/`assistant` messages, 2,000 characters per message, trailing duplicate removal) to resolve follow-up references in task extraction. General non-task replies currently return a static fallback response.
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
- Python **3.12+** (using the root virtual environment `D:\Graduation Project\.venv`)
- [Ollama](https://ollama.com/) running locally with `qwen2.5:3b` pulled:
  ```powershell
  ollama pull qwen2.5:3b
  ```
- Local PostgreSQL service (for running `backend/` alongside `ai-service`)

### Environment Configuration
Copy `ai-service\.env.example` to `ai-service\.env` and configure the shared internal key:

```env
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=qwen2.5:3b
OLLAMA_TIMEOUT_SECONDS=60
INTERNAL_API_KEY=your_shared_internal_api_key_here
BACKEND_MCP_URL=http://127.0.0.1:8000/internal/v1/mcp
MCP_TIMEOUT_SECONDS=10
```

### Start the AI Service (PowerShell)
```powershell
cd "D:\Graduation Project\ai-service"
..\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8001
```

### Run the AI Service Test Suite
```powershell
cd "D:\Graduation Project\ai-service"
..\.venv\Scripts\python.exe -m pytest tests -v
```
- **Sprint 2 Verification:** 167 automated tests passing across schema validation, internal authentication, intent detection, conversation history, MCP client transport/validation, failure paths, and live Ollama extraction.
- **Integration Status:** Empty task-list retrieval and non-persisted proposal flows have been verified end-to-end against the local backend (`:8000` $\leftrightarrow$ `:8001`); live retrieval of a non-empty persisted task via MCP is scheduled for joint integration verification.

---

## 4. Development Roadmap

- **Sprint 1 (Completed):** Hardware-constrained LLM evaluation (`docs/llm_comparison.md`), Ollama proof of concept (`docs/llm_proof_of_concept.md`), initial FastAPI service, and architecture design.
- **Sprint 2 (Current — Ready for Sign-Off):** Structured task proposals, gated chat intent orchestration, bounded history, internal authentication, read-only MCP client (`docs/mcp_integration_plan.md`), timeout/503 error isolation, and 167 passing tests.
- **Sprint 3 (Planned):** AI Study Planning & Scheduling Intelligence—workload analysis, deadline/priority/duration balancing, availability-aware study session distribution, and unschedulable task explanations.
- **Sprint 4 (Planned):** RAG & Academic Document Intelligence (`docs/rag_pipeline.md`)—PDF, DOCX, XLSX, and image/scanned document processing (OCR + configurable vision component), configurable embeddings (`nomic-embed-text`), ChromaDB retrieval with citations, and external web search fallback.
- **Sprint 5 (Planned):** Full Multi-Agent Integration & Evaluation (`docs/agent_workflow.md`)—end-to-end agent handoffs, local hardware memory/latency optimization, accuracy/failure evaluation, and final demonstration.