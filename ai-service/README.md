# SmartStudent AI — AI Service (`ai-service/`)

FastAPI internal microservice powering local LLM inference (Ollama), structured academic task proposal extraction, gated chat intent orchestration, read-only MCP tool integration, study planning advice, and RAG document ingestion & Q&A for SmartStudent AI.

## 1. Implemented Capabilities

### Sprint 1 — Model Selection, Proof of Concept & Service Scaffolding
- **Hardware-Constrained LLM Evaluation (`docs/llm_comparison.md`, `docs/llm_proof_of_concept.md`):** Benchmarked candidate local models against 8 GB RAM / 4 GB VRAM hardware limits and validated `qwen2.5:3b` for structured JSON extraction and `nomic-embed-text` for local embeddings via Ollama.
- **FastAPI Microservice Scaffolding (`app/main.py`, `app/config.py`):** Established the isolated `ai-service` application structure, environment-driven settings (`pydantic-settings`), health check endpoint (`GET /health`), and architecture boundaries (`docs/agent_workflow.md`).

### Sprint 2 — Core AI Service & Chat Orchestration
- **Local LLM Inference (`app/config.py`, `app/agents/task_extraction.py`):** Configurable Ollama integration defaulting to `qwen2.5:3b` (`OLLAMA_TIMEOUT_SECONDS=60`) designed for local hardware constraints.
- **Proposal-Only Task Extraction (`app/schemas/proposal.py`):** Extracts structured `TaskProposal` items (`assignment`, `exam`, `project`, `quiz`, `presentation`, `other`) with timezone-aware relative deadline resolution (`due_date` / `due_date_only` vs. `due_at`) and explicit `warnings`. Tasks are never auto-persisted without explicit student confirmation on the backend.
- **Gated Chat Orchestration (`app/agents/chat_orchestrator.py`):** Clause-level intent detection (`detect_chat_intents`) that distinguishes existing-task queries, new-task proposals, combined requests, and general messages—avoiding unnecessary LLM calls and preventing false-positive task proposals on passive academic statements or completed work.
- **Generated Chat Replies (`app/agents/chat_reply.py`):** General questions, study questions, and greetings receive a plain-text answer from the model (no Markdown, ~150 words, matching the student's language). Task lists and task proposals return exact template replies built from backend data. All model calls for a single message share a 65 s budget (`CHAT_TIME_BUDGET_SECONDS`), below the backend's 75 s timeout.
- **Bounded Conversation History (`app/chat_history.py`):** Normalizes and caps history (latest 10 `user`/`assistant` messages, 2,000 characters per message, trailing duplicate removal) to resolve follow-up references in task extraction and generated replies.
- **Read-Only MCP Client (`app/mcp/client.py`):** Connects to the backend's streamable HTTP MCP server (`POST /internal/v1/mcp`, `mcp==2.3.0`, `httpx2>=2.10.0`, `MCP_TIMEOUT_SECONDS=10`) to invoke `list_tasks`, `get_task`, and `get_availability`, scoped strictly by `X-Student-ID` and `X-Timezone`.
- **Internal Security & Controlled Failures (`app/security.py`, `app/errors.py`):** Constant-time `X-Internal-API-Key` authentication, UUID/IANA timezone validation, and safe HTTP `503` responses (`OllamaUnavailableError`, `MCPUnavailableError`) without leaking internal details.

### Sprint 3 — Study Planning Advice
- **Adaptive Study Plan Advice (`app/schemas/plan_advice.py`, `app/agents/plan_advice.py`):** Recommends task priority ordering, the total minutes per task (`15–1440`; the student's `estimated_minutes` wins, and the model's minutes below the backend's fallback for the task's priority, 180/120/60, become `null` so the backend uses that fallback), single-line plain-text rationales (max 300 chars), and a plain-text period summary (max 1,000 chars) via `POST /internal/v1/plan-advice` (`PLAN_ADVICE_TIMEOUT_SECONDS=50`).
- **MCP Input Resolution & Deterministic Safeguards:** Fetches open tasks (`list_tasks`) and weekly free times (`get_availability`, expanding `default_day` across all weekdays when `uses_default` is `true`) whenever omitted in the request. Short-circuits immediately without calling Ollama when no open tasks remain, drops unknown or duplicate task IDs, strips Markdown, and appends any omitted tasks in deterministic deadline/priority order.
- **Multi-Agent Chat Workflow (`app/agents/workflow.py`):** Every chat message runs through an orchestrator that hands a shared `ChatWorkflowState` from agent to agent: the Task Agent (MCP `list_tasks`, task extraction), the Planning Agent (MCP `get_availability`, plan advice) and the Reply Agent (generated answer). A planning request (*"Help me plan my week"*, *"What should I work on first?"*) is a handoff: the Task Agent collects the open tasks, the Planning Agent advises on exactly those for the coming 7 days, and the chat shows the suggested order, says nothing was saved and points to the app's Plan tab. Each step (agent, action, outcome, time) is recorded in the state; no wire-format change (see `docs/agent_workflow.md`, section 4.3).

### Sprint 4 — RAG Document Ingestion, Q&A & Document Task Extraction
- **Document Ingestion & Deletion (`app/rag/extractors.py`, `app/rag/chunker.py`, `app/rag/embeddings.py`, `app/rag/store.py`):** Synchronous multipart ingestion (`POST /internal/v1/documents`) for PDF (`pypdf`), DOCX (`python-docx`), XLSX (`openpyxl`), and PNG/JPEG images (`Pillow` + `pytesseract` OCR). Enforces encrypted-PDF rejection, `MAX_DOCUMENT_PAGES=100`, and `MAX_IMAGE_PIXELS=20000000` with student-readable `422 {"error_message"}` responses. Splits text into structure-preserving chunks (`500` tokens target, `100` tokens overlap), embeds in batches of 32 via Ollama (`nomic-embed-text`), stores vectors in persistent ChromaDB (`CHROMA_PERSIST_DIR=./data/chroma`) with strict `student_id` + `document_id` tenant isolation, and supports idempotent `204` cleanup via `DELETE /internal/v1/documents/{document_id}`.
- **Semantic Retrieval & Citation-Backed Q&A (`app/rag/retriever.py`, `app/rag/qa.py`, `app/schemas/documents.py`):** Answers questions over selected `document_ids` (or all ingested documents for the student when omitted) via `POST /internal/v1/ask`, returning `status: "answered" | "insufficient_evidence"`, plain-text answers grounded strictly in retrieved excerpts, and deduplicated `citations` (`document_id`, `filename`, `page`, `location`, `excerpt` / `snippet`). Abstains deterministically without calling the LLM when no matching chunks exist or when `document_ids` is empty.
- **Document-Grounded Chat & Document Task Extraction (`app/agents/chat_reply.py`, `app/agents/workflow.py`, `app/rag/qa.py`):** Passes retrieved document chunks to `ReplyAgent` during `POST /internal/v1/chat` when `document_ids` is provided and populates `ChatResponse.citations`. Extends `POST /internal/v1/extract-tasks` to accept `document_id`, extracting academic task proposals from stored document chunks with verified verbatim `evidence` quotes.

## 2. Internal Endpoints

All `/internal/v1/*` endpoints require `X-Internal-API-Key`, `X-Student-ID` (UUID), and `X-Timezone` (IANA timezone) headers.

| Method | Path | Auth | Purpose |
|---|---|---|---|
| `GET` | `/health` | Public | Service health check |
| `POST` | `/internal/v1/extract-tasks` | Internal Headers | Extract structured `TaskProposal` objects from a message or stored `document_id` (with verbatim `evidence`) |
| `POST` | `/internal/v1/chat` | Internal Headers | Route chat requests across MCP task retrieval, proposal extraction, study planning handoffs, and document-grounded replies (`citations`) |
| `POST` | `/internal/v1/plan-advice` | Internal Headers | Suggest task ordering, session minutes, and plain-text rationales for study planning |
| `POST` | `/internal/v1/documents` | Internal Headers | Ingest an uploaded file (`multipart/form-data`), chunk, embed (`nomic-embed-text`), and store vectors in ChromaDB |
| `DELETE` | `/internal/v1/documents/{document_id}` | Internal Headers | Idempotently delete all stored ChromaDB chunks for a student's document (`204`) |
| `POST` | `/internal/v1/ask` | Internal Headers | Answer a question grounded in uploaded documents with structured `citations` and `insufficient_evidence` handling |

## 3. Local Setup & Running

### Prerequisites
- Python **3.12+** with dependencies installed from `requirements.txt` and `requirements-dev.txt`:
  ```powershell
  python -m venv .venv
  .venv\Scripts\python.exe -m pip install -r ai-service\requirements.txt -r ai-service\requirements-dev.txt
  ```
- [Ollama](https://ollama.com/) running locally with both `qwen2.5:3b` and `nomic-embed-text` pulled:
  ```powershell
  ollama pull qwen2.5:3b
  ollama pull nomic-embed-text
  ```
- **Tesseract OCR** (optional, required for `image/png` and `image/jpeg` text extraction): install Tesseract and ensure `tesseract` is available on `PATH`.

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
PLAN_ADVICE_TIMEOUT_SECONDS=50

# --- Documents & RAG (Sprint 4) ---
EMBEDDING_MODEL=nomic-embed-text
CHROMA_PERSIST_DIR=./data/chroma
EMBEDDING_TIMEOUT_SECONDS=60
QUERY_EMBEDDING_TIMEOUT_SECONDS=20
ASK_TIME_BUDGET_SECONDS=65
CHUNK_SIZE_TOKENS=500
CHUNK_OVERLAP_TOKENS=100
MAX_DOCUMENT_PAGES=100
MAX_IMAGE_PIXELS=20000000
RETRIEVAL_TOP_K=6
RETRIEVAL_MAX_DISTANCE=0.75
```

`INTERNAL_API_KEY` must match the value in `backend/.env`. Use `127.0.0.1` instead of `localhost` on Windows to avoid IPv6 resolution delays.

### Start the Service (PowerShell)
```powershell
cd ai-service
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001
```
The backend reaches the service at `AI_SERVICE_URL=http://127.0.0.1:8001`.

## 4. Running Tests

```powershell
cd ai-service
..\.venv\Scripts\python.exe -m pytest
```

- **Full Suite (Sprint 4):** **614 automated tests** covering request/response schemas, internal authentication, chat intent detection, the agent workflow and its planning handoff, bounded conversation history, MCP client transport and validation (`list_tasks`, `get_task`, `get_availability`), planning advice fallbacks/clamping, document extraction/chunking/embeddings/ChromaDB tenant isolation, RAG Q&A citations, quote checks and abstention, document task extraction, controlled `503` failure paths, and live Ollama inference.
- **Live Ollama Tests:** The 22 tests marked `ollama` run against local `qwen2.5:3b` and `nomic-embed-text` and are automatically skipped if Ollama is unavailable. Run only live model tests with:
  ```powershell
  ..\.venv\Scripts\python.exe -m pytest -m ollama
  ```
