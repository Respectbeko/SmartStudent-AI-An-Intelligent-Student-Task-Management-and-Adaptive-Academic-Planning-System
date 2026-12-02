# SmartStudent AI backend

FastAPI + Pydantic + SQLAlchemy + PostgreSQL. It serves the REST API that the Android app uses, as described in [`docs/api-contract.md`](../docs/api-contract.md) (v0.5, with its "Backend decisions (v0.5)" for Sprint 3 and "Backend decisions (Sprint 4)" for documents).

**Sprint 1** is the foundation: settings, database, models, schemas, migrations, the deadline and time zone rules, and `GET /api/v1/health`. **Sprint 2** adds auth, tasks, `tasks/extract` (through the AI service) and confirming proposals, chat, and the MCP server for the AI service. **Sprint 3** adds study plans (generated in a job, confirmed by the student), jobs, the student's weekly free times, the optional `estimated_minutes` on tasks, and the read-only MCP tool `get_availability`. **Sprint 4** adds documents (upload, processing through the AI service, delete), `assistant/ask` with checked citations, citations in chat replies, task extraction from a document as a job, and the read-only MCP tool `list_documents`. **Sprint 5** tests the whole system: an authorization sweep over every route, integration tests against the real AI service and Ollama, and the [architecture](#architecture) and [testing](#tests) notes below.

## Architecture

```
Android app ──REST/JSON + Bearer token──▶ Backend (this folder) ──▶ PostgreSQL
                                            │              ▲
             /internal/v1/..., internal key │              │ MCP, read only: internal key + X-Student-ID
                                            ▼              │
                                     AI service (ai-service/) ──▶ Ollama (qwen2.5:3b, nomic-embed-text), ChromaDB, Tesseract
```

- **The app talks only to the backend.** It never sees an AI key and never reaches the AI service, MCP or Ollama. Its only credential is the student's access token (HS256 JWT, 24 h).
- **The backend owns all data** (students, tasks, proposals, chats, free times, plans, jobs, documents and their files). Every row has a `student_id`, and every query filters by the signed-in student, so another student's id is `404`.
- **The AI service owns no data except document chunks.** The backend calls it at `/internal/v1/...` (`extract-tasks`, `chat`, `plan-advice`, `documents`, `ask`) with the shared `INTERNAL_API_KEY` and the student in `X-Student-ID`. When it needs more (e.g. the student's tasks for a chat), it reads them back over the backend's MCP server, which has only read-only tools and takes the student from the header, never from a tool argument.
- **The AI proposes, the student decides.** New tasks from the AI are stored as proposals for 24 h and become tasks only through `tasks/proposals/confirm`; a study plan is `proposed` until `study-plans/{id}/confirm`. The AI never writes anything.
- **AI answers are untrusted input**: `app/ai_client.py` checks and cuts every field, citations may only name documents the backend sent, and any AI failure is a `503` with nothing saved (study plans are then made without advice).
- **Long work runs in the background inside the server process**: study plan and document extraction jobs (polled through `jobs/{id}`) and document processing (one at a time, polled through `documents/{id}`). No database connection is held while the AI works.
- **Code layout**: routers (`app/routers/`) check the request and the student, `app/planner.py` is the scheduler (pure functions), `app/study_planning.py`, `app/task_extraction.py` and `app/documents.py` run the background work, `app/uploads.py` checks files, `app/models.py` and `migrations/` define the database. See [Layout](#layout).

## Endpoints (under `/api/v1`)

| Method | Path | Notes |
|---|---|---|
| GET | `health` | No auth, no database. |
| POST | `auth/register` | `201` User · `409` taken email · `422` rules (password 8–128, name 2–100). |
| POST | `auth/login` | JSON body. `200 {"access_token", "token_type": "bearer", "expires_in": 86400}` · `401` wrong email or password (same answer and timing for both). |
| GET | `users/me` | The signed-in student. |
| GET | `tasks?status=&course=` | The student's tasks by `due_at`, no deadline last. |
| POST | `tasks` | `201` Task. |
| GET / PATCH / DELETE | `tasks/{id}` | `404` for unknown, malformed or another student's ids. DELETE is `204`. |
| POST | `tasks/extract` | `{"text"}` → the AI service → `200` with stored proposals (24 h); `503` whenever the AI service fails. `{"document_id"}` → `202` Job (`task_extraction`) · `404` unknown or another student's · `409` not `ready`. |
| GET | `tasks/extract/{id}` | The result of a finished `task_extraction` job (its `result_id`): `{"proposed_tasks", "warnings"}`, each proposal with `source_document_id`, for 24 h · `404` unknown, expired or another student's. |
| POST | `chat/messages` | `{"message", "conversation_id"?, "document_ids"?, "client_message_id"?}` → the AI service → `200 {"conversation_id", "reply"}`. `404` unknown, malformed, another student's or expired conversation (7 days without a message) · `409` another message of the conversation is being answered · `422` message blank or over 2000 characters · `503` the AI failed (nothing is saved). A repeated `client_message_id` gets the stored reply without a new AI call. |
| GET | `chat/conversations/{id}/messages` | The conversation oldest first, each reply with its proposed tasks. `404` as above. |
| POST | `tasks/proposals/confirm` | The student's edited fields, all or nothing: `404` unknown or not theirs, `409` already added, `410` expired. `201` with the tasks in request order. |
| GET / PUT | `availability` | The weekly free times `{"slots": [{"day", "start_time", "end_time"}]}` in local `HH:MM`, Monday first. PUT replaces all of them · `422` bad time, end not after start, under 15 minutes, overlap, more than 6 a day. |
| POST | `study-plans/generate` | `{"start_date", "end_date", "daily_study_minutes"?, "task_ids"?}` → `202` Job (`study_plan_generation`). `422` start before today (in `X-Timezone`), end before start, over 14 days, daily minutes not 30–720, `task_ids` empty, over 100, unknown, another student's or done, or no open tasks at all. Never `503`: without the AI the backend plans alone. |
| GET | `jobs/{id}` | `200` Job (`queued`, `running`, `succeeded` or `failed`); on success `result_id` is the plan (`study_plan_generation`) or the extraction (`task_extraction`). `404` unknown, another student's, or 24 h after it finished. A job queued or running for over 10 minutes (a `task_extraction` job: 15) is reported as failed. |
| GET | `study-plans/{id}` | `200` StudyPlan · `404` unknown or another student's · `410` a proposed plan older than 24 h. |
| GET | `study-plans/current` | The confirmed plan · `404` if there is none (never a proposed plan). |
| POST | `study-plans/{id}/confirm` | `200` confirmed plan; it replaces (deletes) the previous confirmed plan · `404` · `409` already confirmed · `410` expired. |
| DELETE | `study-plans/{id}` | `204` discards a proposed plan (also an expired one) · `404` · `409` for the confirmed plan. |
| POST | `documents` | multipart, one part `file` (PDF, DOCX, XLSX, PNG, JPEG) → `202` Document `processing` · `409` 50 documents already · `413` over 10 MB · `415` unsupported type, content not matching the part's type, or a DOCX/XLSX unpacking to over 100 MB · `422` no `file` part. |
| GET | `documents` | The student's documents, newest first. |
| GET / DELETE | `documents/{id}` | The app polls GET until `ready` or `failed`. DELETE is `204`, also while processing. `404` unknown, malformed or another student's. |
| POST | `assistant/ask` | `{"question", "document_ids"?}` (null: all ready documents) → `200 {"status": "answered" \| "insufficient_evidence", "answer", "citations"}` · `404`/`409` for `document_ids` · `422` question blank or over 2000 characters · `503` the AI failed. Nothing is stored. |

Every endpoint except `health`, `auth/register` and `auth/login` needs `Authorization: Bearer <token>`; a missing, invalid or expired token (or one of a deleted account) is `401`, never `403`.

### AI service

`tasks/extract` calls `POST {AI_SERVICE_URL}/internal/v1/extract-tasks` with the `X-Internal-API-Key` header and `{"student_id", "message", "timezone", "current_time_utc"}`, and reads `{"proposals": [...], "warnings": [...]}` (agreed on issue #9). `app/ai_client.py` treats the answer as untrusted: categories and priorities are lower-cased (unknown → `other`/`medium`), a deadline is a valid `due_date` (date only, 23:59 in `X-Timezone`) or a `due_at` with an offset, anything else is no deadline plus a warning, texts are cut to the API limits, and `source_document_id` is ignored for text. A failure of any kind (down, slower than `AI_TIMEOUT_SECONDS`, an error status, an unreadable answer) is a `503` with a student-readable `detail`, and nothing is saved. At most `AI_MAX_CONCURRENT_CALLS` (8) AI calls run at once; more get the same `503` at once, and no database connection is held while the AI works.

### MCP server (AI service → backend)

The AI service's MCP client reads the student's tasks over MCP streamable HTTP at `POST /internal/v1/mcp` (stateless, JSON responses; not part of the app's API). Agreed on issue #9:

| Tool | Does |
|---|---|
| `list_tasks(status?, course?, limit?)` | The student's tasks in the REST `Task` shape, soonest deadline first, plus `total`. |
| `get_task(task_id)` | One of the student's tasks. Another student's or an unknown id is the same tool error. |
| `get_availability()` | Sprint 3: the student's weekly free times in local `HH:MM`, plus `uses_default` and the default day (09:00–21:00) used when there are none. |
| `list_documents(status?)` | Sprint 4: the student's documents, newest first: `id`, `filename`, `content_type`, `status`, `page_count`, `uploaded_at`, plus `total`. Metadata only, never file content. |

All are read only. There are no tools that create, change or delete anything: new tasks come back as proposals in the AI service's answer (`extract-tasks`, later `chat`), which the backend stores and the student confirms in the app; changes and deletes are only suggested in the reply text.

Headers, set by the AI service's code from the backend's request, never by the model:

- `X-Internal-API-Key`: required; missing or wrong is `401` before any tool runs.
- `X-Student-ID`: required, the student the call acts for; not a UUID is `400`, an unknown student a tool error.

No tool takes a `student_id` argument, so a prompt injection can't make the model read another student's tasks. The client needs `mcp` 1.8 or later (streamable HTTP).

### Chat

`chat/messages` calls `POST {AI_SERVICE_URL}/internal/v1/chat` with `{"student_id", "conversation_id", "message", "history", "document_ids", "timezone", "current_time_utc"}` and reads `{"content", "proposals", "citations", "warnings"}` (agreed on issue #9). Both AI calls also send `X-Student-ID` and `X-Timezone`, which the AI service passes on to the MCP tools. `history` is the conversation's last `CHAT_HISTORY_MESSAGES` (10) messages, oldest first; the AI service stores nothing. Proposals are checked like `extract-tasks` and stored for 24 h, linked to the reply. Since Sprint 4 `document_ids` is always an explicit list of the student's ready documents (all of them when the app sends none), and the reply's citations are checked like those of `assistant/ask` and stored with it; warnings are only logged. A reply without text and without proposals gets a fallback text. The student's message and the reply are stored together, only after the AI answered.

### Study plans (the backend schedules, the AI advises)

Decided for contract v0.5 ("Backend decisions (v0.5)", decision 7). `study-plans/generate` checks the request, stores a queued job and answers `202`; the job runs right after the response (a FastAPI background task, `app/study_planning.py`):

1. It loads the open tasks (all, or the chosen ones still open) and the free times, then closes the transaction.
2. It asks the AI service for advice: `POST {AI_SERVICE_URL}/internal/v1/plan-advice` with `{"student_id", "timezone", "current_time_utc", "start_date", "end_date", "daily_study_minutes", "free_times", "tasks": [Task fields]}`, waiting at most `AI_PLAN_ADVICE_TIMEOUT_SECONDS` (60). It reads `{"summary", "tasks": [{"task_id", "minutes", "rationale"}]}`, in the suggested order. (agreed with Person Z on issue #9; his service answers within its own 50 s). Unknown or repeated ids are dropped, minutes are clamped to 15–1440, texts are cut.
3. `app/planner.py` places the sessions and alone enforces the rules: 30 to 90 minutes with a 15-minute break after each (shorter only for a task that needs less in all; a task is never left with a rest under 30 minutes, so 105 minutes become 75 + 30), no overlaps, only in the free times (local times converted per date, so daylight saving changes keep 09:00 at 09:00; without free times 09:00–21:00), never in the past, within the daily limit, ending before the deadline. The needed time is the student's `estimated_minutes`, else the AI's minutes, else 180/120/60 for high/medium/low priority, rounded up to 15 minutes. The default order is earliest deadline first, then priority; the AI's order is used only if it leaves no more time of tasks with a deadline unplanned. What doesn't fit goes to `unscheduled` with a reason such as "Needs about 6 h, but only 2 h fit before the deadline."
4. If the AI is down, slow or answers nothing usable, the plan is made the same way without it, and its `summary` says so. The job still succeeds.
5. The plan is saved as `proposed` for 24 h (`PROPOSAL_TTL_HOURS`); nothing changes until the student confirms it.

Sessions keep the task's id and title even if the task is deleted later (no foreign key), as the contract allows. A database index keeps at most one confirmed plan per student.

#### Scheduling limitations

What the planner doesn't do (yet), so nobody relies on it:

- **Studying already done doesn't count.** Sessions aren't marked as done, so a new plan schedules each open task's full needed time again, even if part of it was studied in an earlier plan. Students can lower `estimated_minutes` to reflect progress.
- **A confirmed plan doesn't follow later changes.** Editing, finishing or deleting a task, or changing the free times, leaves the confirmed plan as it was (a deleted task's sessions keep the old title). The student makes a new plan to catch up.
- **Placement is greedy, not optimal.** Free time goes to tasks in planning order (earliest deadline first, then priority, or the AI's order), so the planner can miss an arrangement that would fit more. What doesn't fit is reported in `unscheduled`, never dropped silently.
- **Free times are the only calendar.** There are no fixed events (lectures, exams), preferred study times or per-task session lengths; the 90-minute maximum and the 15-minute break are fixed.
- **Short leftovers wait.** No session is shorter than 30 minutes unless the whole task needs less, so a 45-minute task with only 40 free minutes waits for the next free time instead of being split into 30 + 15.
- **Plans cover at most 14 days** (`PLAN_DAYS_MAX`), starting today or later.
- **Plan jobs run inside the server process** (FastAPI background tasks, no separate worker). A restart loses a running job; `GET jobs/{id}` then reports it `failed` after `JOB_STALE_MINUTES` (10), and the student generates again. Several backend processes don't share the work.

### Documents (Sprint 4)

Decided in the contract's "Backend decisions (Sprint 4)". Text extraction, chunking, embeddings (`nomic-embed-text`, ChromaDB), OCR of images (Tesseract), retrieval and answers are the AI service's (Person Z); the internal calls below are built on both sides and checked end to end by `tests/live/` (see [Tests](#tests)).

- **Upload** (`app/uploads.py`, `routers/documents.py`): the body is read in pieces and stops at `MAX_FILE_SIZE_BYTES` (10 MB) whatever `Content-Length` says. The real type comes from the first bytes (PDF, PNG, JPEG; DOCX and XLSX as ZIP files with `word/document.xml` or `xl/workbook.xml`) and must match the part's `Content-Type`. The filename keeps only its last path part, without control characters, at most 255 characters (`document` if nothing is left). The file is stored as `UPLOAD_DIR/<document id>` (default `~/.smartstudent/uploads`, outside the repo); the database keeps only metadata.
- **Processing** (`app/documents.py`): one document at a time per backend, in a background thread. The backend counts a PDF's pages (`page_count`; over 100 → `failed`), rejects damaged and password-protected PDFs and images over about 20 megapixels, then sends the file to `POST {AI_SERVICE_URL}/internal/v1/documents` (multipart `file`, `document_id`, `filename`, `content_type`; the student in `X-Student-ID`), waiting up to `AI_DOCUMENT_TIMEOUT_SECONDS` (600). `200 {"page_count", "warnings"}` makes it `ready` (the AI's `page_count` is used for DOCX only); `422 {"error_message"}` shows that message; anything else is the generic failure. A document still `processing` 15 minutes after its processing started is reported `failed`; the time spent waiting for its turn doesn't count (a document that never gets its turn fails after `DOCUMENT_QUEUE_STALE_HOURS`, 24).
- **Delete**: the row and the file at once, then `DELETE {AI_SERVICE_URL}/internal/v1/documents/{id}` (`404` counts as done). If the AI service doesn't answer, `pending_document_deletions` keeps the id and the backend retries every `DOCUMENT_DELETE_RETRY_SECONDS` (60). A document deleted while the AI service reads it is deleted there again afterwards. Tasks, proposals and chat citations made from it stay.
- **Which documents the AI may use**: the backend always sends an explicit list of the student's `ready` documents (`document_ids: null` resolved by the backend). Citations are untrusted: one to a document outside that list, or deleted while the AI answered, is dropped; `document_name` comes from the database; `page` must be within 1 and `page_count`, else `null`; `excerpt` and `location` are cut to 500 and 200 characters; web sources (`"source": "web"`) are dropped until their shape is agreed.
- **`assistant/ask`** calls `POST {AI_SERVICE_URL}/internal/v1/ask` with `{"student_id", "question", "document_ids", "timezone", "current_time_utc"}` and the chat's 75 s timeout. With no ready documents it answers `insufficient_evidence` without calling the AI. An `answered` reply without text or without a valid citation becomes `insufficient_evidence` (`answer` is then `null`).
- **Task extraction from a document** (`app/task_extraction.py`): a `task_extraction` job calls `extract-tasks` with `{"student_id", "document_id", "timezone", "current_time_utc"}` (no `message`; the AI service reads its own chunks), waiting up to `AI_DOCUMENT_EXTRACT_TIMEOUT_SECONDS` (600). Proposals get `source_document_id` = the requested document, never one the AI names. A failure ends the job `failed` with a readable `error_message`.

Limitations: processing runs inside the server process (one thread, no separate worker), so a restart leaves a document that was being processed `processing` until it is reported `failed` and the student uploads again (documents still waiting for their turn are queued again at startup); several backend processes don't share the one-at-a-time rule. Documents aren't re-processed when the AI service changes its model.

## Setup

Python 3.11 or later. Run everything from `backend/`.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt

cp .env.example .env          # then set SECRET_KEY and INTERNAL_API_KEY (the file explains how)
docker compose up -d          # local PostgreSQL on 127.0.0.1:5432
alembic upgrade head          # create the tables
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

- Health check: <http://127.0.0.1:8000/api/v1/health> → `{"status": "ok"}`
- API docs (not in production): <http://127.0.0.1:8000/api/v1/docs>
- From the Android emulator: `http://10.0.2.2:8000/api/v1/`. `--host 0.0.0.0` is needed for that.
- If port 5432 is already taken by another PostgreSQL, `docker compose up` fails: change the host port in `compose.yaml` (e.g. `127.0.0.1:5433:5432`) and in `DATABASE_URL`.

**Without Docker** (a quick local try, not for the demo): SQLite works for everything. Set `DATABASE_URL=sqlite:///C:/smartstudent/dev.db` (any absolute path whose folder exists, so create `C:\smartstudent` first; macOS/Linux `sqlite:////home/you/dev.db`) in `.env`, skip `docker compose`, and run `alembic upgrade head` and `uvicorn` as above.

### The whole system (backend + AI service + Ollama)

Chat, `tasks/extract`, plan advice and documents need Person Z's AI service, which needs Ollama. On one machine:

1. Install [Ollama](https://ollama.com/) and pull the models: `ollama pull qwen2.5:3b` and `ollama pull nomic-embed-text`. For images, install Tesseract OCR and put `tesseract` on `PATH`.
2. Set up the AI service as in [`ai-service/README.md`](../ai-service/README.md) ("Local Setup & Running"): its own venv, `ai-service/.env` with the **same** `INTERNAL_API_KEY` as `backend/.env` and `BACKEND_MCP_URL=http://127.0.0.1:8000/internal/v1/mcp`, then `uvicorn app.main:app --host 127.0.0.1 --port 8001` in `ai-service/`.
3. Start the backend as above; its default `AI_SERVICE_URL` is `http://127.0.0.1:8001`.
4. Check: sign up in the app (or `/api/v1/docs`) and send a chat message such as "What tasks do I have?". A `503` means the AI service or Ollama isn't reachable; its log says which.

Without the AI service the backend still runs: AI calls answer `503`, study plans are made without advice, and uploads end `failed`.

The server refuses to start without `DATABASE_URL`, `SECRET_KEY` and `INTERNAL_API_KEY`; each secret must be at least 32 random characters (the command in `.env.example` makes one). There are no default secrets in the code, so a missing setting can't fall back to a value that is public on GitHub.

In code, use `from app.config import settings` (`settings.SECRET_KEY`, `settings.ACCESS_TOKEN_EXPIRE_MINUTES`, …) and `from app.database import get_db, SessionLocal, engine`. All of them are created on first use, not at import, so tests can import any module without a `.env`. An app made with its own settings (`create_app(settings)`, as in the tests) uses only their `DATABASE_URL`, never the one in `.env`, so running the tests can't touch your database.

## Tests

```bash
pytest -W error
```

`-W error` turns warnings (e.g. an unclosed database connection) into failures; the suite passes with it. By default the database tests use in-memory SQLite, so no PostgreSQL is needed. To run them on PostgreSQL, point `TEST_DATABASE_URL` at an empty database that the tests may wipe:

```bash
docker compose exec db createdb -U smartstudent smartstudent_test
TEST_DATABASE_URL=postgresql+psycopg://smartstudent:smartstudent@127.0.0.1:5432/smartstudent_test pytest -W error
```

**How the tests work.** API tests (`api` fixture in `tests/conftest.py`) run the real app through FastAPI's `TestClient` on an empty test database. The AI service is replaced at the HTTP level by `FakeAIService`, so the real `AIClient` (request bodies, headers, timeouts, answer checks) is what gets tested; `fake_ai.routes[(method, path)]` answers each internal call. Time comes from `app.state.clock`, so expiry rules are tested with a fixed clock. MCP tests send the same JSON-RPC requests as the AI service's MCP client. Documents are processed inline in tests (`app.state.documents.inline = True`).

| File | Covers |
|---|---|
| `test_auth.py`, `test_errors.py`, `test_app.py` | sign-up, sign-in, tokens (`401`, never `403`), error bodies, settings and secrets, startup |
| `test_authorization.py` | **every route** (from the OpenAPI schema, so a new route can't be missed): `401` without a token; another student's ids are `404` (plan `task_ids`: `422`) and change nothing; lists show only the caller's data; nothing the AI proposes is saved before the student confirms; MCP tools see only the student of the header |
| `test_tasks.py`, `test_deadlines.py`, `test_schemas.py`, `test_models.py` | tasks, deadline rules, request/response shapes, database constraints |
| `test_proposals.py`, `test_ai_client.py` | `tasks/extract`, confirming proposals (all or nothing, `409`, `410`), checks on the AI's answers |
| `test_chat.py`, `test_chat_schemas.py` | chat, history, retries with `client_message_id`, citations |
| `test_availability.py`, `test_study_plans.py`, `test_planner.py` | free times, plan jobs, the scheduler's rules, planning with and without AI advice |
| `test_documents.py` | uploads (size, type, ZIP, pages, pixels), processing, delete and AI-side retries, `assistant/ask`, document extraction jobs |
| `test_mcp.py` | the MCP tools, internal key and `X-Student-ID` checks |
| `test_migrations.py` | the migrations build the same schema as the models |
| `live/test_live_system.py` | the real system, see below (skipped unless `LIVE_API_URL` is set) |

**Live system tests** (`tests/live/`) talk over HTTP to a running backend, Person Z's AI service and Ollama, like the app does: text extraction and confirming, chat reading the student's own tasks over MCP (and not another student's), a chat proposal not being saved, a study plan that used the AI's advice, and a document's whole life (processing, a grounded answer with citations only to that document, chat citations, extraction from it, another student getting nothing even when asking the AI service directly, and no chunks left after the delete), and the two ways an upload fails: a damaged PDF at the backend's own check, and a PDF without text (like a scan) rejected by the AI service, whose reason must reach the student unchanged. Model answers vary, so they check what the backend guarantees and only the plainest facts of the answers. Start the system as in "The whole system" above, on a throwaway database (the tests sign up new students), then:

```bash
LIVE_API_URL=http://127.0.0.1:8000/api/v1 LIVE_AI_URL=http://127.0.0.1:8001 LIVE_INTERNAL_API_KEY=<the shared key> pytest -W error tests/live
```

`LIVE_AI_URL` and the key are optional; without them the direct AI-service checks are left out. With a warm model on a GPU they take about 15 s; the first call after Ollama loads a model can take a minute.

Use `127.0.0.1` in database URLs, not `localhost`: `compose.yaml` publishes PostgreSQL on IPv4 only, and on Windows `localhost` tries IPv6 (`::1`) first, which can make every new connection take 30 s. The same goes for `AI_SERVICE_URL` (default `http://127.0.0.1:8001`): through `localhost` each AI call took about 2 s longer. If port 5432 is already taken by another PostgreSQL, change the host port in `compose.yaml` (e.g. `127.0.0.1:5433:5432`) and in the URLs.

## Layout

```
backend/
  app/
    main.py        create_app(): the FastAPI app, routers under /api/v1
    routers/       auth.py (auth, users/me), tasks.py (tasks, extract, confirm), chat.py (chat),
                   availability.py (free times), study_plans.py (study plans, jobs),
                   documents.py (documents, assistant/ask),
                   mcp_server.py (MCP tools for the AI service, /internal/v1/mcp)
    study_planning.py  the study_plan_generation job (advice, scheduling, saving)
    task_extraction.py the task_extraction job (tasks in a document)
    documents.py   document access rules, the processor, AI-side deletion retries
    uploads.py     upload checks: size, real type, ZIP size, filename, PDF pages, image size
    planner.py     the scheduler: pure functions that enforce the plan rules
    clock.py       the current time (replaceable in tests)
    security.py    Argon2 passwords, JWT access tokens, get_current_student
    ai_client.py   the AI service client (extract-tasks, chat, plan-advice, documents, ask) and its answer checks
    config.py      Settings from the environment / .env
    errors.py      422 bodies with messages for students
    database.py    engine, sessions (get_db), Base, UTCDateTime
    models.py      Student, Task, ProposedTask, Conversation, ChatMessage, Availability, StudyPlan,
                   StudySession, UnscheduledTask, Job, Document, ChatCitation, TaskExtraction,
                   PendingDocumentDeletion and the enums
    schemas/       request and response bodies (user, task, proposal, chat, availability, study_plan, document)
    deadlines.py   date-only deadlines and PATCH rules (pure functions)
    timezones.py   X-Timezone header → ZoneInfo (RequestZone dependency)
  migrations/      Alembic; one file per schema change
  tests/           conftest.py (fixtures, FakeAIService); live/ the live system tests
```

## Rules from the contract that the code enforces

- **Enums** are lower-case, exactly as in the contract: status `todo | in_progress | done`, priority `low | medium | high`, category `assignment | exam | project | quiz | presentation | other`. They're stored as text with a CHECK constraint, not as PostgreSQL ENUM types, so adding a value is a simple migration.
- **Timestamps** are always time-zone-aware UTC and are serialized with `Z`. A naive `datetime` is refused when it's saved, and a request timestamp without an offset is a `422`.
- **Deadlines** (contract section "Deadlines"): a deadline has a date and time, a date only, or none. For a date-only deadline, `due_date` is the source of truth, and `due_at` is 23:59 that day in the request's `X-Timezone` (never the server's zone). The database rejects any other combination (`ck_*_deadline_shape`). `app/deadlines.py` has the create and PATCH rules. A PATCH that sends a new `due_at` for a date-only task uses it; it never silently keeps the stored day.
- **PATCH**: only the fields that are sent change, and `null` clears `description`, `course`, `due_at`, `due_date` and `estimated_minutes` (`TaskUpdate.changes()`). `null` for any other field is a `422`.
- **X-Timezone**: a missing or unknown zone falls back to UTC.
- **Emails** are stored lower-cased and are unique. Passwords are 8–128 characters and are never trimmed. Names are 2–100 characters.
- **Students only see their own data**: every table has a `student_id`, and deleting a student deletes their rows. The API calls the account "User" (`users/me`), but the internal names (`Student`, `student_id`) never appear in the JSON.
- **Proposals** (`proposed_tasks`) record `expires_at`, plus `confirmed_at` once they're confirmed, so each one can be confirmed only once. `proposal.is_confirmed` works in Python and in queries.
- **Tasks** have an optional `estimated_minutes` (`null` or 15–1440, contract v0.5) for the study planner. There is no default: without it the planner estimates from the priority. The migration set the old default of 60 to `null`.
- **Availability** (`availabilities`): weekly slots, `day_of_week` 0 (Monday) to 6 (the API uses `monday`…`sunday`), with local `"HH:MM"` `start_time` and `end_time` as sent. The database checks the ranges.
- **Documents** (`documents`): `content_type` is the MIME type, `status` is `processing | ready | failed` (contract values), and there are `page_count` and `error_message`. `file_path` (only the stored name, the document id) and the size stay server-side. Another student's document is always `404`.
- **Errors**: `422` keeps FastAPI's `{"detail": [{"loc", "msg", "type"}]}` shape, because the app joins the `msg` values and shows them. `app/errors.py` writes each `msg` for a student (for example "Password must have at least 8 characters.") and leaves out `input`, so a rejected password is never echoed back. Write `HTTPException` details for students too.
- **Sign-in** accepts any password up to 1024 characters, so a wrong one always gets `401` ("Wrong email or password" in the app), never a `422`.
- **Passwords** are hashed with Argon2 (argon2-cffi), which, unlike bcrypt, has no 72-byte limit. Tokens are HS256 JWTs (PyJWT) with `sub`, `iat` and `exp`; a token without `exp` is refused.
- **Chat** (`schemas/chat.py`, endpoint in a later sprint): `message` is at most 2000 characters after trimming (`422` above that). `conversation_id` isn't parsed as a UUID, so an unknown one gets the agreed `404`. `client_message_id` marks retries of the same message. An assistant reply may have empty `content` only when it proposes tasks; otherwise it gets a fallback text, because the app treats an empty reply as an error.
- **`tasks/extract`** uses the contract names: `{"text"}` or `{"document_id"}` → `{"proposed_tasks", "warnings"}`.

## Schema changes

Change `app/models.py`, then:

```bash
alembic revision --autogenerate -m "short description"
```

Read the generated file before committing it. Autogenerate on SQLite writes boolean defaults as `sa.text('0')`, which PostgreSQL rejects; use `sa.false()` instead. `tests/test_migrations.py` fails if the migrations and the models drift apart.
