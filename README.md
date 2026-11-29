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
        ├──► Local Ollama Runtime (qwen2.5:3b / nomic-embed-text)
        └──► Backend MCP Server (POST /internal/v1/mcp — Read-Only Tools)
```

### Repository Structure & Team Ownership
- **Android Application (`android/`):** Kotlin, Jetpack Compose, Retrofit, and `kotlinx.serialization`. Communicates exclusively with the backend REST API.
- **Backend & MCP Server (`backend/`):** FastAPI REST API, PostgreSQL persistence, JWT authentication, task/proposal CRUD, deterministic study plan scheduling, and the streamable HTTP MCP server. See [`backend/README.md`](backend/README.md) for setup, environment variables, migrations, and tests.
- **AI Service (`ai-service/`):** Local LLM integration via Ollama, academic task proposal extraction, deterministic chat intent routing, bounded conversation history, read-only MCP client integration, study planning advice (`POST /internal/v1/plan-advice`), and RAG document ingestion/Q&A. See [`ai-service/README.md`](ai-service/README.md) for setup, environment variables, internal endpoints, and tests.
- **Shared Architecture & Contracts (`docs/`):** API contract (`docs/api-contract.md`), multi-agent workflow (`docs/agent_workflow.md`), MCP integration plan (`docs/mcp_integration_plan.md`), RAG pipeline specification (`docs/rag_pipeline.md`), and LLM evaluation reports.

---

## 2. Quick Start Overview

To run the full local stack on Windows:

1. **PostgreSQL:** Ensure PostgreSQL is running locally (`127.0.0.1:5432`) with the `smartstudent` database configured as described in [`backend/README.md`](backend/README.md).
2. **Ollama:** Start Ollama locally (`127.0.0.1:11434`) with `qwen2.5:3b` and `nomic-embed-text` pulled (`ollama pull qwen2.5:3b` and `ollama pull nomic-embed-text`).
3. **Backend Service (`:8000`):** Configure `backend/.env` with a shared `INTERNAL_API_KEY`, run Alembic migrations, and start Uvicorn on `http://127.0.0.1:8000` (see [`backend/README.md`](backend/README.md)).
4. **AI Service (`:8001`):** Configure `ai-service/.env` with the matching `INTERNAL_API_KEY` and start Uvicorn on `http://127.0.0.1:8001` (see [`ai-service/README.md`](ai-service/README.md)).

---

## 3. Development Roadmap

- **Sprint 1 (Completed):** Hardware-constrained LLM evaluation (`docs/llm_comparison.md`), Ollama proof of concept (`docs/llm_proof_of_concept.md`), initial FastAPI service, and architecture design.
- **Sprint 2 (Completed):** Structured task proposals, gated chat intent orchestration, bounded history, internal authentication, read-only MCP client (`docs/mcp_integration_plan.md`), timeout/503 error isolation, generated chat replies, and backend/Android core task & chat integration.
- **Sprint 3 (Completed):** Study Planning Advice (`POST /internal/v1/plan-advice`)—analyzing open tasks (`list_tasks`) and student availability (`get_availability`) to recommend task ordering, suggested study minutes, per-task rationales, and a plan summary while the backend's deterministic scheduler places study sessions. In the chat, a multi-agent workflow hands the open tasks from the Task Agent to the Planning Agent (`app/agents/workflow.py`).
- **Sprint 4 (Completed):** RAG & Academic Document Intelligence (`docs/rag_pipeline.md`)—synchronous multipart ingestion (`POST /internal/v1/documents`, `DELETE /internal/v1/documents/{document_id}`) for PDF, DOCX, XLSX, and OCR/scanned images, local embeddings (`nomic-embed-text`), ChromaDB retrieval, citation-backed Q&A (`POST /internal/v1/ask`) with deterministic `insufficient_evidence` handling, document-grounded `POST /internal/v1/chat` replies, and `document_id` task extraction (`POST /internal/v1/extract-tasks`).
- **Sprint 5 (Planned):** Full Multi-Agent Integration & Evaluation (`docs/agent_workflow.md`)—handoffs that include the document assistant, local hardware memory/latency optimization, accuracy/failure evaluation, and final demonstration.