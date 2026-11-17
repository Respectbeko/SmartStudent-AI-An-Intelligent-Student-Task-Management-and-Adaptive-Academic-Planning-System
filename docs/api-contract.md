# SmartStudent AI: API contract (Android ⇄ Backend)

**Status:** Draft v0.2 (2026-11-17), proposed by the Android team (Person S) for the backend team (Person J) and the AI team (Person Z) to review. See the [changelog](#changelog) for what changed since v0.1.
**Source of truth on the Android side:** `android/app/src/main/java/com/smartstudent/ai/data/remote/` (`dto/` and `api/`). The tests in `android/app/src/test/.../data/remote/` lock this format, so please raise changes here rather than diverging silently.

Sections marked **Sprint 2** are needed first. Sprint 3 and 4 sections are early proposals and can change.

## Architecture

```
Android app ──REST/JSON──▶ Backend (FastAPI, Person J) ──▶ AI service (Python, Ollama / agents / RAG, Person Z)
```

- The app only talks to the backend, through the endpoints in this document. It never connects to Ollama, the AI service, MCP servers or the database directly, and it holds no AI keys or service URLs.
- The backend owns authentication, persistence and every call to the AI service. The internal backend ⇄ AI interface is up to Person J and Person Z, and the app doesn't depend on it.
- **The AI proposes, the student decides.** Anything the AI generates that changes the student's data (tasks, study plans) comes back as a *proposal*. Nothing is saved until the student confirms it through an explicit endpoint.

## Conventions

| Topic | Agreement |
|---|---|
| Base URL | `{host}/api/v1/`. The Android emulator reaches a local server at `http://10.0.2.2:8000/api/v1/`. |
| JSON | `snake_case` keys, UTF-8. The app ignores unknown fields, so adding fields is never breaking. Removing or renaming fields is breaking. |
| IDs | Strings (UUIDs recommended). |
| Timestamps | ISO-8601 with a UTC offset, e.g. `"2026-11-20T21:00:00Z"`. Postgres `timestamptz` plus Pydantic `datetime` produces this. The app converts to the phone's local time. |
| Dates | ISO-8601 calendar date, e.g. `"2026-11-17"`. |
| Enums | Lower-case strings, exactly as listed below. An unknown value falls back to a default in the app. |
| Lists | A list field with nothing in it is `[]`. The app also accepts it missing. |
| Auth | `Authorization: Bearer <access_token>` on every endpoint except `health`, `auth/register` and `auth/login`. A missing or expired token returns `401`. |
| PATCH | Only fields present in the body change. The app never sends `null` to mean "clear this field". |
| Errors | FastAPI defaults: `{"detail": "Human readable message"}` for `HTTPException`, and the standard `422` list `{"detail": [{"loc": [...], "msg": "...", "type": "..."}]}` for validation. The app shows `detail` (or the joined `msg` values) to the user, so please write them for students, not developers. |
| Status codes | `200` OK, `201` created, `202` accepted (async processing), `204` no content, `400/422` invalid input, `401` unauthenticated, `404` not found or not owned by the caller, `409` conflict, `413/415` bad upload, `5xx` server error. If the AI service is down or times out, please return `503` with a student-readable `detail`. |
| Secrets | The app holds no API keys. All LLM, agent, RAG and MCP access happens server-side. |
| Timeouts | The app waits up to 90 s for a response (study-plan generation, task extraction and RAG answers can be slow). Anything that can take longer should become a `202` job (see open question 3). |

## Health and auth

| Method | Path | Body | Response |
|---|---|---|---|
| GET | `health` | | `200 {"status": "ok"}` |
| POST | `auth/register` | `{"email", "password", "full_name"}` | `201` User · `409` if the email exists |
| POST | `auth/login` | `{"email", "password"}` (JSON, not form data) | `200 {"access_token": "…", "token_type": "bearer"}` · `401` |
| GET | `users/me` | | `200` User |

User: `{"id": "u1", "email": "ada@uni.edu", "full_name": "Ada Lovelace"}`

## Tasks (Sprint 2)

Each user only sees their own tasks.

| Method | Path | Body | Response |
|---|---|---|---|
| GET | `tasks?status=&course=` | | `200 [Task]` sorted by `due_at` ascending. Both filters are optional. |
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
  "due_at": "2026-11-20T14:00:00Z",
  "priority": "low | medium | high",
  "status": "todo | in_progress | done",
  "created_at": "2026-11-01T10:00:00Z",
  "updated_at": "2026-11-02T08:30:00Z"
}

// TaskCreate: title and due_at are required; priority defaults to "medium"; status starts as "todo"
{"title": "Essay", "description": null, "course": "HIST 110", "due_at": "2026-11-20T10:00:00Z", "priority": "medium"}

// TaskUpdate: any subset of the fields
{"status": "done"}
```

## AI-proposed tasks (new in v0.2, proposal)

The AI can find tasks in a chat message ("I have a physics lab report due Friday") or in an uploaded document (a syllabus or assignment sheet). It never saves them directly. It returns **proposed tasks**, the app shows them in a review list where the student can edit, accept or drop each one, and only the accepted ones are saved.

Proposals reach the app in two ways:
- in a chat reply, as `ChatMessage.proposed_tasks` (see [AI chat](#ai-chat-sprint-2)), Sprint 2;
- from `POST tasks/extract`, on demand, for a document or a pasted piece of text, Sprint 4.

| Method | Path | Body | Response |
|---|---|---|---|
| POST | `tasks/extract` | `{"document_id": "d1"}` **or** `{"text": "…"}`, exactly one of them | `200 {"proposed_tasks": [ProposedTask]}`, possibly empty · `404` unknown document · `409` document not `ready` |
| POST | `tasks/proposals/confirm` | ConfirmProposals | `201 [Task]`, the created tasks in request order · `404` unknown proposal · `409` proposal already confirmed · `422` invalid fields |

```json
// ProposedTask
{
  "id": "pt1",                                 // proposal id, not a task id
  "title": "Lab report: Ohm's law",
  "description": "Include error analysis",     // nullable
  "course": "PHYS 102",                        // nullable
  "due_at": "2026-11-20T14:00:00Z",            // nullable when the AI couldn't find a deadline
  "priority": "low | medium | high",           // defaults to "medium"
  "source_document_id": "d1",                  // nullable; set when extracted from a document
  "evidence": "Lab report due Friday 17:00"    // nullable; the passage the AI based it on
}

// ConfirmProposals: only the proposals the student accepted, with their (possibly edited) fields.
// due_at is required here; the app makes the student pick one when the proposal had none.
{
  "tasks": [
    {"proposal_id": "pt1", "title": "Lab report: Ohm's law", "description": null,
     "course": "PHYS 102", "due_at": "2026-11-20T14:00:00Z", "priority": "high"}
  ]
}
```

Proposals that aren't in the confirm request are discarded. The backend may expire unconfirmed proposals (see open question 7).

## AI chat (Sprint 2)

| Method | Path | Body | Response |
|---|---|---|---|
| POST | `chat/messages` | `{"message": "…", "conversation_id": "c1"}`. Omit `conversation_id` to start a new conversation. | `200 {"conversation_id": "c1", "reply": ChatMessage}` |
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

The backend relays messages to the AI layer (Person Z), which handles natural-language understanding, academic questions and task extraction. It can use the user's tasks and ready documents as context. When the reply relies on the student's documents, `citations` lists the sources the same way `assistant/ask` does. User messages always have empty `citations` and `proposed_tasks`.

## Study plans (Sprint 3, proposal)

| Method | Path | Body | Response |
|---|---|---|---|
| POST | `study-plans/generate` | `{"start_date": "2026-11-17", "end_date": "2026-11-23", "daily_study_minutes": 120, "task_ids": null}` | `200 StudyPlan` with `status: "proposed"` |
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

## Documents and academic assistant (Sprint 4, proposal)

| Method | Path | Body | Response |
|---|---|---|---|
| POST | `documents` | multipart/form-data with a single part named `file`. The part's `Content-Type` is one of the supported types below. | `202 Document` with `status: "processing"` · `413` too large · `415` unsupported type |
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
                                   // e.g. "Sheet 'Grades', rows 4–9" or "Image"
 "excerpt": "Each process gets a small unit of CPU time (time quantum)…"}
```

The app shows `location` when it's present, otherwise "p. {page}", otherwise just the document name.

## Open questions for Person J / Person Z

1. Auth: is JSON login acceptable, or do you prefer FastAPI's `OAuth2PasswordRequestForm` (form-encoded)? Do we need refresh tokens, or is a long-lived access token enough for the demo?
2. Should tasks support AI-generated **subtasks** (mentioned in the README)? If so, we'll add `subtasks: [{id, title, done}]` to Task plus a `POST tasks/{id}/subtasks/generate` endpoint.
3. Latency: with the models running on Ollama, do study-plan generation, `tasks/extract` and chat replies reliably finish in under 90 s? If not, they should become jobs (`202` plus polling), like document processing.
4. Upload limits: maximum file size per type, maximum PDF/DOCX page count, and maximum image resolution?
5. Pagination: the proposal assumes a student has at most a few hundred tasks and returns them all. Is that OK?
6. Images: are they only OCR'd (text in a photo of a whiteboard or an assignment sheet), or also described by a vision model? This changes what citations for images can point to.
7. Proposed tasks: should the backend store proposals (so `proposal_id` can be checked and confirmed only once), and how long do they live? Should a chat reply that contains proposals also be allowed to answer a question in the same message?
8. Chat and documents: should chat use all of the student's ready documents automatically, or should `chat/messages` take a `document_ids` list like `assistant/ask`?

## Changelog

**v0.2 (2026-11-17)**, after Person Z's requirements for the AI service:
- New section *Architecture*: app → backend → AI service only, and the "AI proposes, the student decides" rule.
- New *AI-proposed tasks*: `ProposedTask`, `POST tasks/extract`, `POST tasks/proposals/confirm`.
- `ChatMessage`: added `citations` and `proposed_tasks` (both default to `[]`).
- `StudyPlan`: added `unscheduled`.
- Documents: uploads accept DOCX, XLSX, PNG and JPEG as well as PDF. `Document` gained `content_type`. `Citation` gained `location`, and `page` is null when it doesn't apply.
- Conventions: empty lists, `503` when the AI service is unavailable.
- Open questions 3 and 4 widened. Questions 6–8 added.

**v0.1 (2026-11-16)**: first draft (auth, tasks, chat, study plans, documents and assistant).
