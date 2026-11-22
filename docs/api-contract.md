# SmartStudent AI: API contract (Android ⇄ Backend)

**Status:** Draft v0.3.1 (2026-11-22), proposed by the Android team (Person S) for the backend team (Person J) and the AI team (Person Z) to review. v0.3 records Person Z's answers to the v0.2 open questions, and v0.3.1 records Person J's first answers. Items marked **(v0.3 proposal)** are new suggestions that still need a joint review by all three of us before the contract is final. See the [changelog](#changelog).
**Source of truth on the Android side:** `android/app/src/main/java/com/smartstudent/ai/data/remote/` (`dto/` and `api/`). The tests in `android/app/src/test/.../data/remote/` lock this format, so please raise changes here rather than diverging silently.

Sections marked **Sprint 2** are needed first. Sprint 3 and 4 sections are early proposals and can change.

## Architecture

```
Android app ──REST/JSON──▶ Backend (FastAPI, Person J) ──▶ AI service (Python, Ollama / agents / RAG, Person Z)
                                     ▲                         │
                                     └─ MCP (backend tools) ◀──┘
```

- The app only talks to the backend, through the endpoints in this document. It never connects to Ollama, the AI service, MCP servers or the database directly, and it holds no AI keys or service URLs.
- The backend owns authentication, persistence and every call to the AI service. The internal backend ⇄ AI interface is up to Person J and Person Z and lives outside this document; the app doesn't depend on it.
  - Since v0.3.1: the backend (Python, FastAPI + Pydantic) also runs an MCP server built with the MCP Python SDK. The AI service's MCP client uses it to call backend tools, so the AI agents never touch the database directly. This is server-side only; the app still never connects to MCP.
  - What the interface carries is still open (open question 6). Whatever it looks like, it has to carry what this contract exposes: the student's id and time zone (`X-Timezone`), task and document context, `document_ids` restrictions, proposed tasks (with `due_at: null` when there is no deadline), citations (`page`/`location`/`excerpt`) and student-readable errors.
- **The AI proposes, the student decides.** Anything the AI generates that changes the student's data (tasks, study plans) comes back as a *proposal*. Nothing is saved until the student confirms it through an explicit endpoint.

## Conventions

| Topic | Agreement |
|---|---|
| Base URL | `{host}/api/v1/`. The Android emulator reaches a local server at `http://10.0.2.2:8000/api/v1/`. |
| JSON | `snake_case` keys, UTF-8. The app ignores unknown fields, so adding fields is never breaking. Removing or renaming fields is breaking. |
| IDs | Strings (UUIDs recommended). |
| Timestamps | ISO-8601 with a UTC offset, e.g. `"2026-11-20T21:00:00Z"`. Postgres `timestamptz` plus Pydantic `datetime` produces this. The app converts to the phone's local time. |
| Time zone (v0.3 proposal) | Every request carries `X-Timezone: <IANA id>`, e.g. `X-Timezone: Europe/Istanbul`. The backend passes it to the AI so "due Friday" resolves to the student's Friday, and uses it for date-only deadlines (see [Deadlines](#deadlines-v03-proposal)). |
| Dates | ISO-8601 calendar date, e.g. `"2026-11-17"`. |
| Enums | Lower-case strings, exactly as listed below. An unknown value falls back to a default in the app. |
| Lists | A list field with nothing in it is `[]`. The app also accepts it missing. |
| Auth | `Authorization: Bearer <access_token>` on every endpoint except `health`, `auth/register` and `auth/login`. A missing or expired token returns `401`, and the app then sends the student back to sign in. No refresh tokens for the MVP. |
| PATCH | Only fields present in the body change. v0.3 proposal: sending `null` for a nullable field (`description`, `course`, `due_at`) clears it, like JSON merge-patch (Pydantic's `model_dump(exclude_unset=True)` gives this). |
| Errors | Confirmed by Person J (v0.3.1). FastAPI defaults: `{"detail": "Human readable message"}` for `HTTPException`, and the standard `422` list `{"detail": [{"loc": [...], "msg": "...", "type": "..."}]}` for validation. The app shows `detail` (or the joined `msg` values) to the user, so please write them for students, not developers. |
| Status codes | `200` OK, `201` created, `202` accepted (async processing), `204` no content, `400/422` invalid input, `401` unauthenticated, `404` not found or not owned by the caller, `409` conflict, `413/415` bad upload, `5xx` server error. If the AI service is down or times out, please return `503` with a student-readable `detail`. |
| Secrets | The app holds no API keys. All LLM, agent, RAG and MCP access happens server-side. |
| Timeouts | The app waits up to 90 s for a response. Chat replies and `tasks/extract` stay synchronous (target 5–10 s). Study-plan generation and document processing are asynchronous (`202`, see [Jobs](#jobs-v03-proposal)). Any other operation that can exceed 90 s should become a job too. |

## Health and auth

| Method | Path | Body | Response |
|---|---|---|---|
| GET | `health` | | `200 {"status": "ok"}` |
| POST | `auth/register` | `{"email", "password", "full_name"}` | `201` User · `409` if the email exists |
| POST | `auth/login` | `{"email", "password"}` (JSON, not form data; agreed in v0.3) | `200 {"access_token": "…", "token_type": "bearer", "expires_in": 86400}` · `401`. `expires_in` (seconds) is optional. |
| GET | `users/me` | | `200` User |

User: `{"id": "u1", "email": "ada@uni.edu", "full_name": "Ada Lovelace"}`

## Tasks (Sprint 2)

Each user only sees their own tasks.

| Method | Path | Body | Response |
|---|---|---|---|
| GET | `tasks?status=&course=` | | `200 [Task]`, all of them (no pagination for the MVP), sorted by `due_at` ascending with tasks without a deadline last. Both filters are optional. |
| GET | `tasks/{id}` | | `200 Task` · `404` |
| POST | `tasks` | TaskCreate | `201 Task` |
| PATCH | `tasks/{id}` | TaskUpdate | `200 Task` · `404` |
| DELETE | `tasks/{id}` | | `204` · `404` |

```json
// Task
{
  "id": "7f3c…",
  "title": "Lab report: Ohm's law",
  "description": "Include error analysis",   // nullable
  "course": "PHYS 102",                      // nullable
  "due_at": "2026-11-20T14:00:00Z",          // nullable since v0.3: no deadline
  "due_date_only": false,                    // new in v0.3; see Deadlines below
  "priority": "low | medium | high",
  "status": "todo | in_progress | done",
  "created_at": "2026-11-01T10:00:00Z",
  "updated_at": "2026-11-02T08:30:00Z"
}

// TaskCreate: only title is required (v0.3); priority defaults to "medium"; status starts as "todo"
{"title": "Essay", "description": null, "course": "HIST 110", "due_at": "2026-11-20T10:00:00Z",
 "due_date_only": false, "priority": "medium"}

// TaskUpdate: any subset of the fields
{"status": "done"}
```

### Deadlines (v0.3 proposal)

Not every academic task has a deadline, and the AI must never invent one. A deadline is one of three things:

| Case | `due_at` | `due_date_only` | The app shows |
|---|---|---|---|
| Date and time ("Friday 17:00") | the instant | `false` | "Due Fri, Nov 20 · 17:00" |
| Date only ("by December 1") | 23:59 of that date in the student's time zone (`X-Timezone`) | `true` | "Due Tue, Dec 1" |
| No deadline | `null` | `false` | "No deadline" |

Why a flag instead of a separate date field: `due_at` stays a single sortable instant, so the backend can sort and filter in SQL and the study planner always has a concrete end time. A date-only task becomes overdue after 23:59 that day. Tasks without a deadline are never overdue, never "due today", and are listed last.

## AI-proposed tasks (v0.2, refined in v0.3)

The AI can find tasks in a chat message ("I have a physics lab report due Friday") or in an uploaded document (a syllabus or assignment sheet). It never saves them directly. It returns **proposed tasks**, the app shows them in a review list where the student can edit, accept or drop each one, and only the accepted ones are saved.

Proposals reach the app in two ways:
- in a chat reply, as `ChatMessage.proposed_tasks` (see [AI chat](#ai-chat-sprint-2)), Sprint 2;
- from `POST tasks/extract`, on demand, for a document or a pasted piece of text, Sprint 4.

| Method | Path | Body | Response |
|---|---|---|---|
| POST | `tasks/extract` | `{"document_id": "d1"}` **or** `{"text": "…"}`, exactly one of them | `200 {"proposed_tasks": [ProposedTask]}`, possibly empty · `404` unknown document · `409` document not `ready`. Synchronous, target 5–10 s. |
| POST | `tasks/proposals/confirm` | ConfirmProposals | `201 [Task]`, the created tasks in request order · `404` unknown proposal or another student's · `409` proposal already confirmed · `410` proposal expired · `422` invalid fields |

```json
// ProposedTask
{
  "id": "pt1",                                 // proposal id, not a task id
  "title": "Lab report: Ohm's law",
  "description": "Include error analysis",     // nullable
  "course": "PHYS 102",                        // nullable
  "due_at": "2026-11-20T14:00:00Z",            // null when the source names no deadline; never invented
  "due_date_only": false,                      // new in v0.3; true when the source names a date but no time
  "priority": "low | medium | high",           // defaults to "medium"
  "source_document_id": "d1",                  // nullable; set when extracted from a document
  "evidence": "Lab report due Friday 17:00",   // nullable; the passage the AI based it on
  "expires_at": "2026-11-21T10:00:00Z"         // new in v0.3, nullable; confirming after this returns 410
}

// ConfirmProposals: only the proposals the student accepted, with their (possibly edited) fields.
// v0.3: due_at is optional; the student may save a task without a deadline.
{
  "tasks": [
    {"proposal_id": "pt1", "title": "Lab report: Ohm's law", "description": null,
     "course": "PHYS 102", "due_at": "2026-11-20T14:00:00Z", "due_date_only": false, "priority": "high"}
  ]
}
```

Proposal storage (agreed in v0.3): the backend stores every proposal it returns, so each `id` can be verified, belongs to exactly one student and can be confirmed only once. Unconfirmed proposals expire after **24 hours** (initial value). Confirming is all or nothing: if any proposal in the request fails with `404`, `409` or `410`, no task is saved. Proposals that aren't in the confirm request are discarded.

## AI chat (Sprint 2)

| Method | Path | Body | Response |
|---|---|---|---|
| POST | `chat/messages` | `{"message": "…", "conversation_id": "c1", "document_ids": ["d1"]}`. Omit `conversation_id` to start a new conversation. `document_ids` (new in v0.3) is optional; omitted or `null` means all of the student's ready documents. | `200 {"conversation_id": "c1", "reply": ChatMessage}`. Synchronous; the backend returns `503` if the AI doesn't answer in time. |
| GET | `chat/conversations/{id}/messages` | | `200 [ChatMessage]`, oldest first |

```json
// ChatMessage
{
  "id": "m2",
  "role": "user | assistant",
  "content": "Round-robin gives each process a fixed time quantum…",
  "created_at": "…",
  "citations": [Citation],          // new in v0.2; [] when the reply isn't based on documents
  "proposed_tasks": [ProposedTask]  // new in v0.2; [] when the message doesn't mention tasks
}
```

The backend relays messages to the AI layer (Person Z), which handles natural-language understanding, academic questions and task extraction. It can use the user's tasks and ready documents as context. When the reply relies on the student's documents, `citations` lists the sources the same way `assistant/ask` does. One assistant reply can both answer a question (`content`, `citations`) and propose tasks (`proposed_tasks`); the proposals still need the confirm endpoint before anything is saved. User messages always have empty `citations` and `proposed_tasks`.

## Study plans (Sprint 3, proposal)

| Method | Path | Body | Response |
|---|---|---|---|
| POST | `study-plans/generate` | `{"start_date": "2026-11-17", "end_date": "2026-11-23", "daily_study_minutes": 120, "task_ids": null}` | v0.3: `202 Job` of type `study_plan_generation`. On success the job's `result_id` is the new plan's id, with `status: "proposed"`. |
| GET | `study-plans/{id}` | | `200 StudyPlan` · `404` (new in v0.3) |
| GET | `study-plans/current` | | `200 StudyPlan` · `404` if none |
| POST | `study-plans/{id}/confirm` | | `200 StudyPlan` with `status: "confirmed"` · `409` if already confirmed |

`daily_study_minutes` and `task_ids` are optional (`null` means all open tasks).

```json
// StudyPlan
{
  "id": "p1",
  "status": "proposed | confirmed",
  "created_at": "…",
  "summary": "Front-loads the Linear Algebra set because it is due first.",  // nullable
  "sessions": [
    {"id": "s1", "task_id": "7f3c…", "title": "Problem set 4: exercises 4.1–4.3",
     "start_at": "2026-11-17T15:00:00Z", "end_at": "2026-11-17T16:30:00Z",
     "rationale": "Due tomorrow; highest priority."}   // task_id and rationale are nullable
  ],
  "unscheduled": [                                      // new in v0.2; [] when everything fit
    {"task_id": "9a1b…", "title": "History essay",
     "reason": "Needs about 6 h but only 2 h are free before the deadline."}   // reason is nullable
  ]
}
```

`unscheduled` is part of the scheduling result: open tasks the planner couldn't fit into the window. The app shows them as a warning under the sessions so the student can extend the window, raise the daily minutes or reprioritize.

## Jobs (v0.3 proposal)

Long-running AI work returns `202 Accepted` with a Job, and the app polls it. Study-plan generation is the first user. Any other operation that turns out to take longer than 90 s can move to the same pattern without new endpoints.

| Method | Path | Body | Response |
|---|---|---|---|
| GET | `jobs/{id}` | | `200 Job` · `404` unknown, expired or another student's |

```json
// Job
{
  "id": "j1",
  "type": "study_plan_generation",              // plain string; the app ignores types it doesn't know
  "status": "queued | running | succeeded | failed",
  "result_id": "p1",                            // nullable; set when succeeded. study_plan_generation → a study plan id
  "error_message": null,                        // nullable; student-readable reason when failed
  "created_at": "2026-11-20T10:00:00Z",
  "updated_at": "2026-11-20T10:00:40Z"
}
```

The app polls about every 2 seconds while the screen is open and gives up after 5 minutes with an error. A failed job shows `error_message`.

Documents keep their own `status` (`processing → ready | failed`) instead of a separate job, because the student already sees each document's state in the document list. If the backend prefers to run document processing through the same job system internally, that's fine, as long as `GET documents/{id}` reflects it.

## Documents and academic assistant (Sprint 4, proposal)

| Method | Path | Body | Response |
|---|---|---|---|
| POST | `documents` | multipart/form-data with a single part named `file`. The part's `Content-Type` is one of the supported types below. | `202 Document` with `status: "processing"` · `413` larger than 10 MB · `415` unsupported type |
| GET | `documents` | | `200 [Document]`, newest first |
| GET | `documents/{id}` | | `200 Document` (the app polls this until `ready` or `failed`) |
| DELETE | `documents/{id}` | | `204` |
| POST | `assistant/ask` | `{"question": "…", "document_ids": null}` (`null` means all ready documents) | `200 Answer` |

Supported upload types (new in v0.2):

| Type | MIME type |
|---|---|
| PDF | `application/pdf` |
| Word (DOCX) | `application/vnd.openxmlformats-officedocument.wordprocessingml.document` |
| Excel (XLSX) | `application/vnd.openxmlformats-officedocument.spreadsheetml.sheet` |
| Image | `image/png`, `image/jpeg` |

The app only offers these types in its file picker and sends the original filename. The backend should still check the real file type and return `415` for anything else. Older formats (`.doc`, `.xls`) are not supported.

Upload limits (agreed in v0.3 as initial values, to be tested before they're final):

| Limit | Value | Checked | When exceeded |
|---|---|---|---|
| File size | 10 MB (10 × 1024 × 1024 bytes) | by the app before uploading, and by the backend | `413` |
| Pages (PDF, DOCX) | 100 | during processing | document ends `failed` with an `error_message` |
| Image resolution | about 20 megapixels | during processing | document ends `failed` with an `error_message` |

Images (agreed in v0.3) go through both OCR (text in photos and scans) and a vision model (diagrams, charts, other visual content). Image citations use `location` to point at the relevant part, e.g. `"Image: bar chart, top right"`.

```json
// Document
{"id": "d1", "filename": "os-lecture-7.pdf",
 "content_type": "application/pdf",                    // new in v0.2; one of the MIME types above
 "status": "processing | ready | failed",
 "page_count": 42,                                     // nullable; null for XLSX and images
 "error_message": null,                                // nullable; student-readable reason when failed
 "uploaded_at": "…"}

// Answer: "insufficient_evidence" is a normal 200 response, not an error
{
  "status": "answered | insufficient_evidence",
  "answer": "Round-robin scheduling assigns each process a fixed time quantum…",  // null when insufficient_evidence
  "citations": [Citation]
}

// Citation (used by Answer and ChatMessage)
{"document_id": "d1", "document_name": "os-lecture-7.pdf",
 "page": 12,                       // nullable; 1-based, for PDF and DOCX
 "location": null,                 // new in v0.2, nullable; human-readable position when "page" doesn't apply,
                                   // e.g. "Sheet 'Grades', rows 4–9" or "Image: bar chart, top right"
 "excerpt": "Each process gets a small unit of CPU time (time quantum)…"}
```

The app shows `location` when it's present, otherwise "p. {page}", otherwise just the document name.

## Decisions from the v0.2 open questions

Answered by Person Z on 2026-11-20. Person J hasn't answered yet; the auth and storage items are Person J's to implement.

| # | Question | Decision |
|---|---|---|
| 1 | Auth format | JSON login with a single access token. A `401` sends the student back to sign in. Token lifetime and expiry handling are up to Person J. |
| 2 | AI subtasks | Postponed until after the MVP. |
| 3 | Latency | `tasks/extract` and chat are synchronous (target 5–10 s, measured ≈ 5 s in a first test). Study-plan generation and document processing are asynchronous. Anything that can exceed 90 s becomes a job. |
| 4 | Upload limits | 10 MB per file, 100 pages for PDF/DOCX, about 20 MP for images. Initial values, to be tested. |
| 5 | Pagination | None for the MVP. Can be added later. |
| 6 | Images | OCR plus a vision model. Citations use `location`. |
| 7 | Proposed tasks | Stored by the backend, owned by one student, confirmable once, expire after 24 h. A chat reply can answer and propose tasks at once. |
| 8 | Chat and documents | All ready documents by default, plus an optional `document_ids` on `chat/messages`. |

## Answers from Person J (v0.3.1)

Received on 2026-11-22. The other questions in GitHub issue #3 are still open; without answers by 2026-11-25 the app builds against the defaults listed there.

| Topic | Answer |
|---|---|
| Backend stack | Python, FastAPI, Pydantic for validation. |
| Error format (issue #3, question 6) | FastAPI defaults as described under [Conventions](#conventions): `422` validation errors and `{"detail": ...}` bodies. |
| Backend ⇄ AI transport (part of open question 6) | An MCP server in the backend (MCP Python SDK) that the AI service's MCP client calls. The AI never accesses the database directly. |

## Open questions (v0.3), for the joint review

1. **Deadlines (Person J, Person Z):** is `due_at` plus `due_date_only` (see [Deadlines](#deadlines-v03-proposal)) OK, or do you prefer a separate `due_date` field?
2. **Time zone (Person J, Person Z):** is the `X-Timezone` request header OK, or should the time zone be stored on the user profile?
3. **Jobs (Person J, Person Z):** is the Job shape OK? How long are finished jobs kept? Should `tasks/extract` for a large document become a job too?
4. **PATCH null clearing (Person J):** OK to treat explicit `null` as "clear this field" for `description`, `course` and `due_at`?
5. **Token lifetime (Person J):** how long is an access token valid, and will `auth/login` return `expires_in`?
6. **Backend ⇄ AI interface (Person J, Person Z):** the transport is decided (MCP, see above). Still open: request and response formats, student context, proposals, citations, document references and errors. Not part of this document, but it has to carry everything listed under [Architecture](#architecture).

## Changelog

**v0.3.1 (2026-11-22)**, after Person J's first answers:
- Recorded Person J's answers: FastAPI + Pydantic, and the FastAPI default error format is confirmed.
- Architecture: the backend runs an MCP server for the AI service. This is server-side only and doesn't change the app.
- Open question 6 narrowed to the interface contents. No endpoint or field changes.

**v0.3 (2026-11-20)**, after Person Z's answers to the v0.2 open questions:
- Recorded the decisions on all 8 v0.2 open questions (see the table above). Subtasks postponed, no pagination, JSON login with `401` → sign in again, optional `expires_in` on the login response.
- Deadlines: `Task.due_at` is nullable, and `due_date_only` added to Task, TaskCreate, TaskUpdate, ProposedTask and ConfirmProposals. `due_at` is optional when creating or confirming. Tasks without a deadline sort last. (proposal)
- New `X-Timezone` request header. (proposal)
- New *Jobs* section: `Job` and `GET jobs/{id}`. `study-plans/generate` now returns `202 Job`, and `GET study-plans/{id}` was added. (proposal)
- Proposed tasks: stored by the backend, 24 h expiry, `expires_at`, `410` for expired proposals, confirm is all or nothing.
- `chat/messages`: optional `document_ids`. A reply can answer and propose tasks at once.
- Documents: upload limits (10 MB, 100 pages, about 20 MP); images use OCR plus vision, with `location` citations.
- PATCH: explicit `null` clears a nullable field. (proposal)
- New open questions 1–6 for the joint review.

**v0.2 (2026-11-17)**, after Person Z's requirements for the AI service:
- New section *Architecture*: app → backend → AI service only, and the "AI proposes, the student decides" rule.
- New *AI-proposed tasks*: `ProposedTask`, `POST tasks/extract`, `POST tasks/proposals/confirm`.
- `ChatMessage`: added `citations` and `proposed_tasks` (both default to `[]`).
- `StudyPlan`: added `unscheduled`.
- Documents: uploads accept DOCX, XLSX, PNG and JPEG as well as PDF. `Document` gained `content_type`. `Citation` gained `location`, and `page` is null when it doesn't apply.
- Conventions: empty lists, `503` when the AI service is unavailable.
- Open questions 3 and 4 widened. Questions 6–8 added.

**v0.1 (2026-11-16)**: first draft (auth, tasks, chat, study plans, documents and assistant).
