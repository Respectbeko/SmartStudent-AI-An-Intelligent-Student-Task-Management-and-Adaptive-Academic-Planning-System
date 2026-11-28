# SmartStudent AI: API contract (Android ⇄ Backend)

**Status:** v0.5 (2026-11-27), agreed for Sprints 3 and 4. It adds study plans, free times and jobs (Sprint 3) and documents and the academic assistant (Sprint 4) to v0.4, which was agreed for Sprint 2. Person J left the backend questions to us, so they were decided in [Backend decisions (v0.5)](#backend-decisions-v05-2026-11-25) and [Backend decisions (Sprint 4)](#backend-decisions-sprint-4-2026-11-26), and both are built. Person Z answered the document questions on issue #9, and his side of the document calls is settled. The plan-advice call is agreed too. Still open with Person Z: web citations, which are left out of Sprint 4 (see [Open questions](#open-questions-v05)); until he confirms them the backend drops web citations. Earlier versions: v0.3 records Person Z's answers to the v0.2 open questions, v0.3.1 Person J's first answers, and v0.4 the answers in issues #3 (Person J) and #9 (Person Z) plus the backend decisions of 2026-11-25. See the [changelog](#changelog).
**Source of truth on the Android side:** `android/app/src/main/java/com/smartstudent/ai/data/remote/` (`dto/` and `api/`). The tests in `android/app/src/test/.../data/remote/` lock this format, so please raise changes here rather than diverging silently.

All sections are agreed. A change goes into a new contract version with a changelog entry; what is still open is listed under [Open questions](#open-questions-v05).

## Architecture

```
Android app ──REST/JSON──▶ Backend (FastAPI, Person J) ──▶ AI service (Python, Ollama / agents / RAG, Person Z)
                                     ▲                         │
                                     └─ MCP (backend tools) ◀──┘
```

- The app only talks to the backend, through the endpoints in this document. It never connects to Ollama, the AI service, MCP servers or the database directly, and it holds no AI keys or service URLs.
- The backend owns authentication, persistence and every call to the AI service. The internal backend ⇄ AI interface is up to Person J and Person Z and lives outside this document; the app doesn't depend on it.
  - Since v0.3.1: the backend (Python, FastAPI + Pydantic) also runs an MCP server built with the MCP Python SDK. The AI service's MCP client uses it to call backend tools, so the AI agents never touch the database directly. This is server-side only; the app still never connects to MCP.
  - **AI permissions (agreed 2026-11-25, issue #9):** for the MVP the AI's MCP tools are `list_tasks` and `get_task`, joined by `get_availability` in Sprint 3 and `list_documents` in Sprint 4, all read only. There are no MCP tools that create, update or delete anything. New tasks come back as proposals in the AI service's answer to the backend (`/internal/v1/extract-tasks`, and `/internal/v1/chat` for chat), which the backend checks, stores for 24 h and returns as `proposed_tasks`; they become tasks only through the confirm endpoint. The student's identity reaches the MCP tools only through headers set by the AI service's code (`X-Student-ID`), never through tool arguments the model fills in. When a student asks the AI to change or delete a task, the AI suggests it in its text reply and the student does it in the app. Proposed changes (`proposed_changes`, with an `updated_at` check against overwriting newer edits) may come after the MVP, in their own list and confirm endpoint, never inside `proposed_tasks`.
  - The interface is agreed (see [Backend decisions](#backend-decisions-v04-2026-11-25), row 9): `POST /internal/v1/extract-tasks` and `POST /internal/v1/chat` from the backend to the AI service, `POST /internal/v1/plan-advice` since Sprint 3 (see [Backend decisions (v0.5)](#backend-decisions-v05-2026-11-25), decision 7), `POST`/`DELETE /internal/v1/documents` and `POST /internal/v1/ask` since Sprint 4 (see [Backend decisions (Sprint 4)](#backend-decisions-sprint-4-2026-11-26)), and read-only MCP tools the other way. It carries what this contract exposes: the student's id and time zone (`X-Timezone`), task and document context, `document_ids` restrictions, proposed tasks (with `due_at: null` when there is no deadline), citations (`page`/`location`/`excerpt`) and student-readable errors.
- **The AI proposes, the student decides.** Anything the AI generates that changes the student's data (tasks, study plans) comes back as a *proposal*. Nothing is saved until the student confirms it through an explicit endpoint.

## Conventions

| Topic | Agreement |
|---|---|
| Base URL | `{host}/api/v1/`. The Android emulator reaches a local server at `http://10.0.2.2:8000/api/v1/`. |
| JSON | `snake_case` keys, UTF-8. The app ignores unknown fields, so adding fields is never breaking. Removing or renaming fields is breaking. |
| IDs | Strings (UUIDs recommended). |
| Timestamps | ISO-8601 with a UTC offset, e.g. `"2026-11-20T21:00:00Z"`. Confirmed in v0.4: the backend always returns time-zone-aware UTC timestamps with `Z` (Postgres `DateTime(timezone=True)`), never naive ones. The app converts to the phone's local time, and treats a timestamp without an offset as a server error. |
| Time zone | Agreed in v0.4. Every request carries `X-Timezone: <IANA id>`, e.g. `X-Timezone: Europe/Istanbul`. The backend passes it (with the current UTC time) to the AI so "due Friday" resolves to the student's Friday, and uses it for date-only deadlines (see [Deadlines](#deadlines-agreed-in-v04)). A missing or unknown zone falls back to UTC. |
| Dates | ISO-8601 calendar date, e.g. `"2026-11-17"`. |
| Enums | Lower-case strings, exactly as listed below, in requests and responses. An unknown value falls back to a default in the app, so a different spelling isn't an error but loses the value (e.g. `"completed"` would show as `todo`). The AI service may use other spellings internally; the backend converts them before they reach the API. |
| Lists | A list field with nothing in it is `[]`. The app also accepts it missing. |
| Auth | `Authorization: Bearer <access_token>` on every endpoint except `health`, `auth/register` and `auth/login`. A missing or expired token returns `401`, and the app then sends the student back to sign in. No refresh tokens for the MVP. |
| PATCH | Only fields present in the body change. Sending `null` for a nullable field (`description`, `course`, `due_at`, `due_date`) clears it, like JSON merge-patch. The backend implements this with Pydantic's `model_dump(exclude_unset=True)` (v0.4). |
| Errors | Confirmed by Person J (v0.3.1). FastAPI defaults: `{"detail": "Human readable message"}` for `HTTPException`, and the standard `422` list `{"detail": [{"loc": [...], "msg": "...", "type": "..."}]}` for validation. The app shows `detail` (or the joined `msg` values) to the user, so please write them for students, not developers. |
| Status codes | `200` OK, `201` created, `202` accepted (async processing), `204` no content, `400/422` invalid input, `401` unauthenticated, `404` not found or not owned by the caller, `409` conflict, `413/415` bad upload, `5xx` server error. If the AI service is down or times out, please return `503` with a student-readable `detail`. |
| Secrets | The app holds no API keys. All LLM, agent, RAG and MCP access happens server-side. |
| Timeouts | The app waits up to 90 s for a response. Chat replies and `tasks/extract` for text stay synchronous: chat takes about 5–15 s, and 15–45 s when it searches several documents (Person J, v0.4, on Ollama with Qwen 2.5 3B). Study-plan generation, document processing and `tasks/extract` for a document are asynchronous (`202`, see [Jobs](#jobs-agreed-in-v04)). Any other operation that can exceed 90 s should become a job too. |

## Health and auth

| Method | Path | Body | Response |
|---|---|---|---|
| GET | `health` | | `200 {"status": "ok"}` |
| POST | `auth/register` | `{"email", "password", "full_name"}`. v0.4: `password` 8–128 characters, `full_name` 2–100 characters; otherwise `422`. | `201` User · `409` if the email exists (confirmed in v0.4) |
| POST | `auth/login` | `{"email", "password"}` (JSON, not form data; agreed in v0.3) | `200 {"access_token": "…", "token_type": "bearer", "expires_in": 86400}` · `401`. `expires_in` (seconds) is optional. |
| GET | `users/me` | | `200` User |

User: `{"id": "u1", "email": "ada@uni.edu", "full_name": "Ada Lovelace"}`

The app calls `users/me` right after `auth/login`, with the new token. There is no logout endpoint: signing out only forgets the token on the device (both confirmed in v0.4).

## Tasks (Sprint 2)

Each user only sees their own tasks.

| Method | Path | Body | Response |
|---|---|---|---|
| GET | `tasks?status=&course=` | | `200 [Task]`, all of them (no pagination for the MVP), sorted by `due_at` ascending with tasks without a deadline last. Both filters are optional. |
| GET | `tasks/{id}` | | `200 Task` · `404` |
| POST | `tasks` | TaskCreate | `201 Task` |
| PATCH | `tasks/{id}` | TaskUpdate | `200 Task` · `404` |
| DELETE | `tasks/{id}` | | `204` · `404`. The app treats `404` as success, because the task is gone either way (deleted on another device, or a retried delete that already went through). |

```json
// Task
{
  "id": "7f3c…",
  "title": "Lab report: Ohm's law",
  "description": "Include error analysis",   // nullable
  "course": "PHYS 102",                      // nullable
  "due_at": "2026-11-20T14:00:00Z",          // nullable since v0.3: no deadline
  "due_date_only": false,                    // new in v0.3; see Deadlines below
  "due_date": null,                          // new in v0.4: "YYYY-MM-DD" when due_date_only is true, else null
  "priority": "low | medium | high",
  "status": "todo | in_progress | done",
  "category": "assignment | exam | project | quiz | presentation | other",   // new in v0.4
  "estimated_minutes": 90,                   // v0.5: nullable, 15–1440; how long the student expects it to take
  "created_at": "2026-11-01T10:00:00Z",
  "updated_at": "2026-11-02T08:30:00Z"
}

// TaskCreate: only title is required (v0.3); priority defaults to "medium", category to "other";
// status starts as "todo"
{"title": "Essay", "description": null, "course": "HIST 110", "due_at": "2026-11-20T10:00:00Z",
 "due_date_only": false, "priority": "medium", "category": "assignment"}

// v0.5: TaskCreate and TaskUpdate also take "estimated_minutes" (optional; null clears it on PATCH).
// When it's null, the planner estimates from the priority (see Study plans).

// TaskUpdate: any subset of the fields
{"status": "done"}
```

### Deadlines (agreed in v0.4)

Not every academic task has a deadline, and the AI must never invent one. A deadline is one of three things:

| Case | `due_at` | `due_date_only` | `due_date` | The app shows |
|---|---|---|---|---|
| Date and time ("Friday 17:00") | the instant | `false` | `null` | "Due Fri, Nov 20 · 17:00" |
| Date only ("by December 1") | 23:59 of that date in the student's time zone (`X-Timezone`) | `true` | `"2026-12-01"` | "Due Tue, Dec 1" |
| No deadline | `null` | `false` | `null` | "No deadline" |

- For a date-only deadline, `due_date` is the source of truth. The backend computes `due_at` from it (23:59 in the request's `X-Timezone`, not 00:00 and not the server's zone). `due_at` stays a single sortable instant, so the backend can sort and filter in SQL and the study planner always has a concrete end time.
- The app sends `due_date` whenever a deadline is date-only (create, PATCH, confirm), together with `due_at` and `due_date_only: true`. When it sets a timed deadline or removes the deadline, it sends `due_date: null`.
- The app reads `due_date` when `due_date_only` is true, so a date-only deadline shows on the same day in every time zone. Without `due_date` it falls back to the day of `due_at`.
- A date-only task becomes overdue after 23:59 that day. Tasks without a deadline are never overdue, never "due today", and are listed last.
- **(decided in v0.4)** On PATCH, if a request changes `due_at` of a date-only task but leaves out `due_date`, the backend uses the new `due_at`: the task stays date-only and its day becomes the day of the new `due_at` in `X-Timezone` (23:59). It never silently keeps the stored day. The app always sends both, so this only protects other clients.

### Category (new in v0.4)

`category` is the kind of academic task, as the AI classifies it: `assignment`, `exam`, `project`, `quiz`, `presentation` or `other` (default). It's on `Task`, `TaskCreate`, `TaskUpdate`, `ProposedTask` and the confirm body. The app treats an unknown value as "not set". The app doesn't let the student change it yet: it sends `category` only when it knows the value, and leaves it out otherwise, so the backend keeps the stored value (or uses `other` on create).

## AI-proposed tasks (v0.2, refined in v0.3)

The AI can find tasks in a chat message ("I have a physics lab report due Friday") or in an uploaded document (a syllabus or assignment sheet). It never saves them directly. It returns **proposed tasks**, the app shows them in a review list where the student can edit, accept or drop each one, and only the accepted ones are saved.

Proposals reach the app in two ways:
- in a chat reply, as `ChatMessage.proposed_tasks` (see [AI chat](#ai-chat-sprint-2)), Sprint 2;
- from `POST tasks/extract`, on demand, for a document or a pasted piece of text, Sprint 4.

| Method | Path | Body | Response |
|---|---|---|---|
| POST | `tasks/extract` | `{"document_id": "d1"}` **or** `{"text": "…"}`, exactly one of them | `200 {"proposed_tasks": [ProposedTask], "warnings": ["…"]}`, possibly empty · `404` unknown document · `409` document not `ready` · `422` text longer than 20,000 characters, or both or neither of `text`/`document_id` · `503` when the AI service is unavailable (nothing is saved). Synchronous for `text`. For a `document_id` it always returns `202 Job` (decided in v0.4, see [Jobs](#jobs-agreed-in-v04)). `warnings` (new in v0.4, default `[]`) are student-readable notes. |
| GET | `tasks/extract/{id}` | | `200 {"proposed_tasks": [ProposedTask], "warnings": ["…"]}`, the result of a finished extraction job (`id` is the job's `result_id`) · `404` unknown, expired (after 24 h) or another student's. Sprint 4. |
| POST | `tasks/proposals/confirm` | ConfirmProposals | `201 [Task]`, the created tasks in request order · `404` unknown proposal or another student's · `409` proposal already confirmed · `410` proposal expired · `422` invalid fields, the same proposal twice, or a body with only `proposal_ids`. When several apply, `404` wins over `409`, and `409` over `410`. |

```json
// ProposedTask
{
  "id": "pt1",                                 // proposal id, not a task id
  "title": "Lab report: Ohm's law",
  "description": "Include error analysis",     // nullable
  "course": "PHYS 102",                        // nullable
  "due_at": "2026-11-20T14:00:00Z",            // null when the source names no deadline; never invented
  "due_date_only": false,                      // new in v0.3; true when the source names a date but no time
  "due_date": null,                            // new in v0.4; "YYYY-MM-DD" when due_date_only is true
  "priority": "low | medium | high",           // defaults to "medium"
  "category": "assignment",                    // new in v0.4; see Category
  "source_document_id": "d1",                  // nullable; set when extracted from a document
  "evidence": "Lab report due Friday 17:00",   // nullable; the passage the AI based it on
  "expires_at": "2026-11-21T10:00:00Z"         // new in v0.3, nullable; confirming after this returns 410
}

// ConfirmProposals: only the proposals the student accepted, with their (possibly edited) fields.
// v0.3: due_at is optional; the student may save a task without a deadline.
// v0.4: due_date as in Deadlines; category is left out when the app doesn't know it, and the
// backend then keeps the proposal's category.
{
  "tasks": [
    {"proposal_id": "pt1", "title": "Lab report: Ohm's law", "description": null,
     "course": "PHYS 102", "due_at": "2026-11-20T14:00:00Z", "due_date_only": false, "priority": "high",
     "category": "assignment"}
  ]
}
```

What the AI fills in for the MVP (Person Z, v0.4): `title`, the deadline as a date only (`due_date_only: true` with `due_date`, or no deadline), `priority` and `category`. `description`, `course` and `evidence` may be `null`. `source_document_id` is `null` for proposals from text or chat, and the requested document for proposals from a document (Sprint 4, see [Backend decisions (Sprint 4)](#backend-decisions-sprint-4-2026-11-26), decision 9). Times of day may come later.

The confirm body carries the student's edits on purpose: the student may change the title, course, deadline or priority before saving, and the saved task must have those values, not the AI's originals ("the student decides"). **(v0.4, issue #3)** The backend's first version takes only `{"proposal_ids": [...]}`; please accept the body above instead.

Proposal storage (agreed in v0.3): the backend stores every proposal it returns, so each `id` can be verified, belongs to exactly one student and can be confirmed only once. Unconfirmed proposals expire after **24 hours** (initial value). Confirming is all or nothing: if any proposal in the request fails with `404`, `409` or `410`, no task is saved. Proposals that aren't in the confirm request are discarded.

## AI chat (Sprint 2)

| Method | Path | Body | Response |
|---|---|---|---|
| POST | `chat/messages` | `{"message": "…", "conversation_id": "c1", "document_ids": ["d1"]}`. Omit `conversation_id` to start a new conversation. `document_ids` (new in v0.3) is optional; omitted or `null` means all of the student's ready documents. **(decided in v0.4)** `client_message_id` (optional string, sent by the app) is the same on every retry of one message. If the backend already answered that id for this student, it returns the same reply again without asking the AI, so a retry after a timeout doesn't produce a second answer or duplicate proposals. A reply with an empty `content` has at least one proposed task. A continued conversation is answered in the same conversation; the app only adopts a reply's `conversation_id` when its message started a new conversation. | `200 {"conversation_id": "c1", "reply": ChatMessage}`. Synchronous; the backend returns `503` if the AI doesn't answer in time. |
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

Agreed in v0.4:
- `message` is at most 2000 characters. The app checks this before sending, and the backend returns `422` above it.
- An unknown or expired `conversation_id` returns `404`. The app then starts a new conversation.
- Message ids are UUIDs, unique across all conversations.
- Replies take about 5–15 s, and 15–45 s when the AI searches several documents (Person J, on Ollama with Qwen 2.5 3B; Person Z's first target was 5–10 s). Not guaranteed, it depends on hardware, model and request. The app's 90 s timeout is the maximum, and the backend returns `503` if the AI service is down or times out.
- Decided on 2026-11-25 (backend): a conversation expires after **7 days** without a message; then `chat/messages` with its id and `GET chat/conversations/{id}/messages` return `404`. The AI sees up to the last 10 earlier messages of the conversation; the AI service stores nothing itself.
- Decided on 2026-11-25 (backend): `client_message_id` (optional, a UUID the app creates per message and reuses on Retry). If the student already sent a message with the same `client_message_id`, the backend returns the stored reply with `200` and doesn't ask the AI again.
- Decided on 2026-11-25 (backend): an assistant reply's `content` may be empty only when it has `proposed_tasks`. If the AI returns neither, the backend sends a short fallback text instead.
- A course filter for chat isn't planned yet.

## Study plans (Sprint 3, agreed in v0.5)

| Method | Path | Body | Response |
|---|---|---|---|
| POST | `study-plans/generate` | `{"start_date": "2026-11-30", "end_date": "2026-12-06", "daily_study_minutes": 120, "task_ids": null}` | `202 Job` of type `study_plan_generation` · `422` for a request outside the limits below, or when there's nothing to plan. If the AI service is unavailable, the backend still makes the plan with its own rules (v0.5, see [Backend decisions](#backend-decisions-v05-2026-11-25)). On success the job's `result_id` is the new plan's id, with `status: "proposed"`. If the planner fails, the job is `failed` with a student-readable `error_message`. |
| GET | `study-plans/{id}` | | `200 StudyPlan` · `404` unknown or another student's · `410` a proposed plan older than 24 h (v0.5) |
| GET | `study-plans/current` | | `200 StudyPlan`, the **confirmed** plan in effect · `404` if the student has none (v0.5: never a proposed plan) |
| POST | `study-plans/{id}/confirm` | | `200 StudyPlan` with `status: "confirmed"`; it replaces the previous confirmed plan · `404` · `409` if it's already confirmed · `410` expired |
| DELETE | `study-plans/{id}` | | `204`: discards a **proposed** plan (v0.5) · `404` · `409` if it's confirmed. The app treats `404` as done. |

Request rules (v0.5; the app checks them before sending, the backend answers `422` with a student-readable `detail`):
- `start_date` is today or later, in the request's `X-Timezone`. `end_date` is on or after `start_date`, and the period covers at most **14 days** (both ends included).
- `daily_study_minutes` is optional: `null` or left out means no daily limit beyond the free times, otherwise 30–720.
- `task_ids` is optional: `null` or left out means all of the student's open tasks; otherwise 1–100 ids of the student's own open tasks. Unknown ids are `422`.
- Sessions are only placed in the student's [free times](#free-times-sprint-3-agreed-in-v05), in the request's time zone. Without any free times, the planner uses 09:00–21:00 every day.

Plan rules (v0.5):
- **The AI proposes, the student decides.** A generated plan is `proposed` and changes nothing until it's confirmed. Confirming makes it the student's plan and replaces the previous confirmed one (the backend may keep old plans as history; the app never shows them).
- A proposed plan expires after **24 hours**, like proposed tasks: `GET` and `confirm` then answer `410`. Unconfirmed proposals can be discarded with `DELETE`.
- `study-plans/current` returns only the confirmed plan. The app reaches a proposed plan through the job's `result_id` and keeps that id itself, so leaving the screen (or Android ending the app) doesn't lose it.
- Sessions don't overlap, lie inside the plan's period and the student's free times, and end before the task's deadline. `start_at`/`end_at` are UTC with an offset, like every timestamp.
- A session's `task_id` may point to a task that was deleted since; the app then shows the session without a link.

```json
// StudyPlan
{
  "id": "p1",
  "status": "proposed | confirmed",
  "created_at": "…",
  "start_date": "2026-11-30",                       // v0.5: the period asked for
  "end_date": "2026-12-06",
  "summary": "Front-loads the Linear Algebra set because it is due first.",  // nullable
  "sessions": [
    {"id": "s1", "task_id": "7f3c…", "title": "Problem set 4: exercises 4.1–4.3",
     "start_at": "2026-11-30T15:00:00Z", "end_at": "2026-11-30T16:30:00Z",
     "rationale": "Due tomorrow; highest priority."}   // task_id and rationale are nullable
  ],
  "unscheduled": [                                      // new in v0.2; [] when everything fit
    {"task_id": "9a1b…", "title": "History essay",
     "reason": "Needs about 6 h but only 2 h are free before the deadline."}   // reason is nullable
  ]
}
```

`unscheduled` is part of the scheduling result: open tasks the planner couldn't fit into the window. The app shows them as a warning under the sessions so the student can extend the window, raise the daily minutes or add free times. The app shows the plan day by day, together with the deadlines of the student's open tasks in its period (from `GET tasks`).

## Free times (Sprint 3, agreed in v0.5)

The student's weekly free times, which the planner fills with study sessions. They are **local wall-clock times** in the student's time zone (the request's `X-Timezone`), not UTC, so "Monday 09:00–12:00" stays 09:00–12:00 when daylight saving time starts or ends.

| Method | Path | Body | Response |
|---|---|---|---|
| GET | `availability` | | `200 {"slots": [AvailabilitySlot]}`, `[]` when none are set |
| PUT | `availability` | `{"slots": [AvailabilitySlot]}` | `200 {"slots": [...]}` as saved; it **replaces** every slot · `422` for an invalid slot |

```json
// AvailabilitySlot
{"day": "monday", "start_time": "09:00", "end_time": "12:00"}
```

- `day`: `monday | tuesday | wednesday | thursday | friday | saturday | sunday`.
- `start_time`/`end_time`: `"HH:MM"`, 24-hour clock. The end is after the start on the same day (a slot can't cross midnight), and a slot lasts at least 15 minutes.
- At most 6 slots per day. Slots on the same day may touch (`09:00–12:00` and `12:00–13:00`) but not overlap.
- The backend sorts them by day (Monday first), then start time.
- The backend stores the local times as sent (the `availabilities` table moved from `day_of_week` 0–6 and UTC times in Sprint 3), and the planner converts them with the student's time zone for each date.

## Jobs (agreed in v0.4)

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

The app polls about every 2 seconds while the screen is open and gives up after 5 minutes with an error. A failed job shows `error_message`. Finished jobs are kept for 24 hours, then `GET jobs/{id}` returns `404` (Person J, v0.4).

v0.4: `tasks/extract` with a `document_id` returns `202 Job` (type `task_extraction`), while extraction from `text` stays synchronous (Person J). Decided on 2026-11-25 (backend): every document extraction is a job, whatever its size, so the app has one path and there's no "large" threshold to agree on. When the job succeeds, its `result_id` is an extraction id, and `GET tasks/extract/{result_id}` returns the same `{"proposed_tasks", "warnings"}` body as the synchronous call, for 24 hours.

Documents keep their own `status` (`processing → ready | failed`) instead of a separate job, because the student already sees each document's state in the document list. If the backend prefers to run document processing through the same job system internally, that's fine, as long as `GET documents/{id}` reflects it.

## Documents and academic assistant (Sprint 4, agreed in v0.5)

| Method | Path | Body | Response |
|---|---|---|---|
| POST | `documents` | multipart/form-data with a single part named `file`. The part's `Content-Type` is one of the supported types below. | `202 Document` with `status: "processing"` · `409` 50 documents already · `413` larger than 10 MB · `415` unsupported type |
| GET | `documents` | | `200 [Document]`, newest first |
| GET | `documents/{id}` | | `200 Document` (the app polls this until `ready` or `failed`) · `404` |
| DELETE | `documents/{id}` | | `204` · `404` unknown or another student's (the app counts it as success) |
| POST | `assistant/ask` | `{"question": "…", "document_ids": null}` (`null` means all ready documents) | `200 Answer` · `404`/`409` for `document_ids` · `422` · `503` AI unavailable |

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

Images (agreed in v0.3) were to go through both OCR (text in photos and scans) and a vision model (diagrams, charts, other visual content). For Sprint 4 Person Z uses OCR only (issue #9, 2026-11-27), so image citations have `location: "OCR text"`. A vision model may follow in Sprint 5 if memory allows; its citations would point at the relevant part, e.g. `"Image: bar chart, top right"`.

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
 "page": 12,                       // nullable; 1-based, PDF only (DOCX uses "location", Person Z 2026-11-27)
 "location": null,                 // new in v0.2, nullable; human-readable position when "page" doesn't apply,
                                   // e.g. "Sheet 'Grades', rows 4–9" or "Image: bar chart, top right"
 "excerpt": "Each process gets a small unit of CPU time (time quantum)…"}
```

The app shows `location` when it's present, otherwise "p. {page}", otherwise just the document name.

**Web sources (v0.4 proposal, still open; not in Sprint 4).** When the student's documents don't hold enough information, the AI may use web sources (Person Z, v0.4), and the student must be able to tell them apart. Until Person Z confirms this shape (open question 1), the backend drops web citations and the app never sees them:

```json
{"source": "web",                  // "document" (default) | "web"
 "url": "https://…",               // set for web sources
 "document_id": null, "document_name": "Page title",   // document_id is null for web sources
 "page": null, "location": null,
 "excerpt": "…"}
```

## Decisions from the v0.2 open questions

Answered by Person Z on 2026-11-20. Person J confirmed 1, 2, 4, 5, 7 and 8 on 2026-11-24 (issue #3, see the v0.4 answers below); the auth and storage items are Person J's to implement.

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

## Answers from Person J and Person Z (v0.4)

Received on 2026-11-24 in GitHub issues #3 (Person J) and #9 (Person Z). Where the backend code on `main` already shows an answer, that's noted.

| Topic | Answer |
|---|---|
| Auth | Password 8–128 characters, `409` for a taken email, `users/me` right after login, no logout endpoint (Person J). The code also requires `full_name` to be 2–100 characters and returns `expires_in: 86400`. |
| Timestamps | Always UTC with `Z`, never naive (Person J). |
| Deleting a missing task | `404` (Person J); the app counts it as success. |
| Deadlines | `due_date: "YYYY-MM-DD"` for date-only deadlines (Person Z and Person J). The AI extracts dates only, for now no times (Person Z). |
| Category | Add it to `Task` and `ProposedTask` (Person Z); the backend already has it. |
| AI fields for the MVP | `title`, date, `priority`, `category`. `description`, `course` and `evidence` stay `null` until Sprint 4; the backend defaults `priority` to `medium` (Person Z and Person J). |
| Proposals | Stored in a `proposed_tasks` table with UUIDs and a 24 h expiry, confirmable once (Person J). |
| Login and token | JSON login returning `access_token`, `token_type` and `expires_in: 86400`: tokens last 24 h, there's no refresh token, and a `401` signs the student out (Person J). |
| PATCH and time zone | Explicit `null` clears a nullable field, omitted fields stay unchanged. `X-Timezone` on every request, UTC when it's missing (Person J). |
| Jobs | Shape OK. Finished jobs kept 24 h. `tasks/extract` for a large document returns `202 Job`; text extraction stays synchronous (Person J). |
| Proposals (confirm) | Confirming runs in one database transaction, so it's all or nothing (Person J). |
| v0.2 decisions | Upload limits (10 MB with `413`, 100 pages, about 20 MP), no pagination, chat `document_ids`, and subtasks postponed are all confirmed (Person J). |
| Chat | Answer and propose in one reply (Person Z). 2000 characters, enforced with `422`. `404` for an unknown or expired conversation. Message ids are globally unique UUIDs (Person J). About 5–15 s per reply, 15–45 s with document search; `503` when the AI is down or times out; 90 s timeout OK (Person J and Person Z). |
| Web sources | Planned for RAG, clearly marked, with a URL; citation shape to be agreed (Person Z). |
| Backend ⇄ AI | MCP tools scoped to the student: tasks, availability, document metadata. The backend passes the current UTC time and the student's time zone to the AI (Person J). |
| AI permissions | Agreed by all three on 2026-11-25 (issue #9): over MCP the AI only reads tasks (`list_tasks`, `get_task`). Proposals come back in the AI service's answers (`extract-tasks`, `chat`), not through an MCP tool; `create_proposed_task` was dropped the same day so each chat reply keeps its own proposals. Updates and deletes are suggested in the reply text only; proposed changes are postponed until after the MVP (Person Z, Person J, Person S). See [Architecture](#architecture). |
| Backend ⇄ AI calls | Agreed on issue #9: `POST /internal/v1/extract-tasks` and `POST /internal/v1/chat` with `X-Internal-API-Key`, both answering `{"proposals", "warnings"}` with the same proposal fields (`title`, `description`, `course`, `due_date_only`, `due_date`, `due_at`, `priority`, `category`, `evidence`, `source_document_id`); chat adds `content` and `citations`. The AI service may send categories capitalized; the backend lower-cases them, so the API always uses the lower-case values. The AI service stores no conversations: the backend sends up to the last 10 messages as `history` (Person Z, Person S). The backend's chat side is built as proposed (PR #22) and confirmed for Person J on 2026-11-26, see [Backend decisions (v0.5)](#backend-decisions-v05-2026-11-25). |
| Local testing | `health`, `auth/*` and `tasks/*` (including `tasks/extract` and confirm) run locally on port 8000 (`http://10.0.2.2:8000/api/v1/` from the emulator) since 2026-11-25 (backend on `main`, PR #15–#17). The app was tested against them on the emulator. |
| Demo URL | Local `http://10.0.2.2:8000/api/v1/` for now. Decided on 2026-11-26 for Person J: a local network, see [Backend decisions (v0.5)](#backend-decisions-v05-2026-11-25). |

## Backend decisions (v0.4, 2026-11-25)

Person S now builds the backend together with Person J, and decided the backend's open questions in line with the code on `main`:

| Former open question | Decision |
|---|---|
| 1. Confirm body | The student's edited fields (`{"tasks": [...]}`). A body with only `proposal_ids` is `422`. Implemented. |
| 2. `tasks/extract` names | The contract names: `{"text"}` or `{"document_id"}` → `{"proposed_tasks", "warnings"}`. `{"message"}` → `{"proposals"}` is only the internal backend ⇄ AI call. Implemented. |
| 3. Date-only PATCH | A new `due_at` without `due_date` is used, never dropped for the stored day (see [Deadlines](#deadlines-agreed-in-v04)). Implemented. |
| 4. `chat/messages` | Built next in the backend, with `client_message_id` and the empty-`content` rule (see [AI chat](#ai-chat-sprint-2)). |
| 6. Conversation memory | 10 earlier messages as context, 7 days without a message until a conversation expires (`404`). |
| 7. Enum values | The contract's lower-case values everywhere in the API. The backend lower-cases what the AI service sends. Implemented. |
| 8. Extraction jobs | Every document extraction is a `202 Job`; the result comes from `GET tasks/extract/{result_id}` for 24 hours. Sprint 4. |
| 9. Backend ⇄ AI interface | `extract-tasks` implemented; `chat` as proposed on issue #9 (10 messages, 75 s backend timeout, `503` for the app on any failure). MCP: read-only `list_tasks`/`get_task` at `/internal/v1/mcp` (PR #20). |

## Backend decisions (v0.5, 2026-11-25)

Person S decided the backend's v0.5 questions, because Person J is busy (he keeps his names and branches, and can still raise changes):

| Former open question | Decision |
|---|---|
| 2. Study-plan limits | As drafted: start today or later, at most 14 days, `daily_study_minutes` `null` or 30–720, `task_ids` `null` or 1–100 own open tasks. `422` with a student-readable `detail` otherwise. |
| 3. Current plan and expiry | As drafted: `study-plans/current` returns only the confirmed plan (`404` if none); proposed plans expire after 24 h (`410`); `DELETE study-plans/{id}` discards a proposed plan; confirming replaces the previous confirmed plan. |
| 4. Free times | Local `"HH:MM"` times with weekday names, as in [Free times](#free-times-sprint-3-agreed-in-v05). The `availabilities` table changes to store them as sent (a migration from 0–6 and UTC). |
| 6. Estimated effort | `estimated_minutes` joins Task, TaskCreate and TaskUpdate as an optional, nullable field (15–1440). The backend stores `null` when it isn't given (no default of 60, so the fallback below applies). Without it, the planner uses 180 / 120 / 60 minutes for high / medium / low priority. The app's task form sets it when a task is created or edited (an emptied field sends `null`). The confirm body for proposals doesn't take it, so the student adds an estimate after saving. |
| 7. Who plans (new) | **The backend schedules, the AI advises.** See below. |
| 8. Chat side of the backend ⇄ AI call (2026-11-26) | Confirmed as built in PR #22: the backend sends up to the last 10 messages as `history`, waits at most 75 s, and answers `503` to the app when the AI service fails, times out or answers something unusable. |
| 9. Demo URL (2026-11-26) | A local network, no tunnel or VM. The backend, the AI service and Ollama run on one laptop (`uvicorn --host 0.0.0.0 --port 8000`); the phone joins the same Wi-Fi, or the laptop's hotspot if the university Wi-Fi keeps devices apart. The app gets a demo build whose base URL is the laptop's address (`http://<LAN IP>:8000/api/v1/`), set when it's built; only that build allows plain HTTP. A tunnel would need internet and put the backend online, and a VM can't run Ollama well. Set up in Sprint 5. Decided on 2026-11-27: the laptop is Person S's, which already runs Ollama with `qwen2.5:3b` on its GPU. |

How a plan is made (decision 7):
1. `study-plans/generate` checks the request, creates the job and answers `202`. The job loads the open tasks, the free times and the period.
2. It asks the AI service for advice: an internal call (`POST /internal/v1/plan-advice`, agreed with Person Z on issue #9, see open question 5) with the tasks (id, title, course, category, priority, status, deadline, `estimated_minutes`), the period, the daily limit, the free times and the time zone. The AI may answer, per task, an order, the minutes it needs and a short rationale, plus a plan `summary`. Person Z's planning agents may read more through the read-only MCP tools (`list_tasks`, `get_task`, and a new read-only `get_availability` in local time).
3. The backend's own scheduler places the sessions. It alone enforces the rules: sessions of 30 to 90 minutes with a 15-minute break after each (shorter only for a task that needs less in all, and no leftover piece under 30 minutes), no overlaps, only inside the free times (or 09:00–21:00), within the daily limit, ending before the deadline. It writes the `unscheduled` reasons. AI answers are untrusted: unknown task ids are dropped, minutes are clamped to 15–1440.
4. If the AI is unavailable, slow or answers something unusable, the backend schedules with its own order (earliest deadline first, then priority) and estimates, and the `summary` says the plan was made without the AI. The job still succeeds.
5. The plan is saved as `proposed`. Nothing changes until the student confirms it.

## Backend decisions (Sprint 4, 2026-11-26)

Person S decided the backend side of [Documents and academic assistant](#documents-and-academic-assistant-sprint-4-agreed-in-v05) for Person J (he agreed that we decide; he can still raise changes). Text extraction, chunking, embeddings, retrieval and answers stay with Person Z; the internal calls below were agreed with him on issue #9 (2026-11-27).

| Topic | Decision |
|---|---|
| 1. Storage | Files are stored on the backend's disk under `UPLOAD_DIR` (outside the repo), named by the document id, never by the uploaded filename. The database keeps only the metadata. The file is kept until the student deletes the document or the account. |
| 2. Upload checks | The backend reads the upload in pieces and stops at 10 MB (`413`), whatever `Content-Length` says. It checks the real type from the file's first bytes (PDF, PNG, JPEG; DOCX and XLSX as ZIP files with `word/document.xml` or `xl/workbook.xml`), and the result must match the part's `Content-Type`, otherwise `415`. DOCX and XLSX files that unpack to more than 100 MB are `415` too (zip bombs). The filename is reduced to its last path part, without control characters, at most 255 characters (`"document"` if nothing is left). |
| 3. Limit per student | At most 50 documents per student. Another upload is `409` with a student-readable `detail` ("You have 50 documents. Delete one to upload another."). |
| 4. Processing | After `202`, a background task sends the file to the AI service, one document at a time per backend (one Ollama). Before that, the backend checks what it can cheaply: PDF page count (sets `page_count`, more than 100 pages → `failed`) and image size (more than about 20 MP → `failed`). The AI service checks DOCX pages and answers `page_count` for DOCX. If the AI service is down, times out (10 min) or answers something unusable, the document ends `failed` with "This document couldn't be processed. Please try uploading it again." A document still `processing` after 15 minutes (for example after a restart) is reported as `failed`. |
| 5. Delete | `DELETE documents/{id}` deletes the row and the file and answers `204`; unknown or another student's id is `404` (the app counts it as success, like tasks). Deleting while `processing` is allowed. The backend then asks the AI service to delete the document's chunks, and retries in the background if it's down, so a deleted document never comes back in answers (see 7). Tasks and proposals made from it stay; their `source_document_id` may then point to a deleted document. |
| 6. Access | Every document endpoint is scoped to the signed-in student; another student's id is always `404`. `document_ids` on `chat/messages`, `assistant/ask` and `tasks/extract`: unknown or another student's → `404`, not `ready` → `409` (as `extract` does today). |
| 7. Which documents the AI may use | The backend resolves `document_ids: null` to the list of the student's `ready` documents and always sends that explicit list to the AI service. The AI service searches only those. Citations are untrusted: a citation to a document outside the list is dropped, `document_name` comes from the backend's database, `page` must be within 1 and `page_count` (else `null`), `excerpt` and `location` are cut to 500 and 200 characters. |
| 8. `assistant/ask` | Synchronous, like chat: `question` 1–2000 characters (`422`), 75 s backend timeout, `503` when the AI fails. Nothing is stored (no history). With no `ready` documents the backend answers `200` `insufficient_evidence` with no citations, without calling the AI (until web sources are agreed). `answered` without an `answer` is turned into `insufficient_evidence`. |
| 9. Extraction from a document | `tasks/extract` with `document_id` becomes the `task_extraction` job (see [Jobs](#jobs-agreed-in-v04)). The backend calls `extract-tasks` with `document_id` instead of `message`; the AI service reads its own chunks. 10 min timeout; a failure ends the job `failed` with a readable `error_message`. Every proposal's `source_document_id` is the requested document; the AI's own value is ignored (changed on 2026-11-27, when it was built; before: "kept only if it's the requested document"). |
| 10. MCP | One new read-only tool, `list_documents`, scoped to `X-Student-ID` like the others: id, filename, `content_type`, `status`, `page_count`, `uploaded_at`, only the student's own documents. No tool returns file content. This is the "approved academic search" side of the backend: the AI may only search documents the backend names (7) or this tool lists. |
| 11. Web sources | Until Person Z confirms the shape (open question 1), the backend drops `"source": "web"` citations, and those without a `https://` `url`. |

Built in the backend on 2026-11-27 as described above (`backend/README.md` → "Documents (Sprint 4)"). Person J left these decisions to us; also decided for him that day: the extras in his closed PRs #45–#52 aren't added now (a list of all study plans: the contract keeps only the current plan; marking sessions done: after the MVP, with app screens and planner changes; the MCP tool `get_latest_study_plan`: when the AI service needs it; `create_proposed_task`: no, MCP stays read only), and his review isn't required for the backend PR.

Internal calls (agreed with Person Z on issue #9, comment 7225746100; all with `X-Internal-API-Key`, `X-Student-ID`), as the backend calls them:
- `POST /internal/v1/documents` (multipart: `file`, plus `document_id`, `filename`, `content_type`) → `200 {"page_count": 12 | null, "warnings": []}`, or `422 {"error_message": "…"}` for a file it can't read (shown to the student as the document's `error_message`).
- `DELETE /internal/v1/documents/{document_id}` → `204`, also when it doesn't know the id.
- `POST /internal/v1/ask` `{"student_id", "question", "document_ids", "timezone", "current_time_utc"}` → `200 {"status", "answer", "citations", "warnings"}`, citations as `{document_id, page, location, excerpt}` (the backend adds `document_name`).
- `extract-tasks` and `chat` gain `document_ids` / `document_id` as described in 7 and 9: `chat` always gets an explicit list (`[]` means no documents), and `extract-tasks` for a document gets `{"student_id", "document_id", "timezone", "current_time_utc"}` without `message`. `chat` citations use the same shape as `ask`.

## Open questions (v0.5)

1. **Web citations (Person Z, after Sprint 4):** Person Z left web citations out of Sprint 4 (issue #9, 2026-11-27). The shape under [Documents](#documents-and-academic-assistant-sprint-4-agreed-in-v05) waits for him to confirm it; until then the backend drops web citations (Sprint 4 decision 11).
5. **Plan advice (Person Z, issue #9): settled** (comment 7226830923). He uses the shape the backend calls (`backend/app/ai_client.py`): the request with the tasks, period, daily limit and free times, and the answer `{"summary": "…" | null, "tasks": [{"task_id", "minutes" | null, "rationale" | null}]}` with `tasks` in the suggested order. "No advice": `200` with `tasks: []` (he sends it when no task is open, without calling the model; the backend asks only when tasks are open, and plans without advice if it ever gets one), or `503` when Ollama or MCP is down. His own limit is `PLAN_ADVICE_TIMEOUT_SECONDS=50`, under the backend's 60 s; a live run on `qwen2.5:3b` took about 9.5 s. Texts are plain, no Markdown: `summary` 2–3 sentences (about 200–350 characters, the backend keeps up to 1000), `rationale` one sentence (about 60–120 characters, up to 300).
6. **Documents (Person Z, issue #9): settled** (comment 7225746100). His service matches the calls as the backend makes them (`[]` means no documents, `extract-tasks` with `document_id` and no `message`, `chat` citations shaped like `ask`, `DELETE` answers `204` for unknown ids and is safe to repeat, `422` messages under 300 characters). `ask` and `chat` with documents answer within the 75 s timeout (retrieval under 1 s, his 65 s model budget; insufficient evidence skips the model). Images: OCR only in Sprint 4. Embeddings: `nomic-embed-text` through Ollama. His dates: `POST`/`DELETE /internal/v1/documents` by 2026-12-04, `ask`, `chat` with documents and `extract-tasks` with a document by 2026-12-08. Demo laptop needs, on top of `qwen2.5:3b`: `ollama pull nomic-embed-text`, `ai-service/requirements.txt`, and Tesseract OCR (without it, scans and images end `failed` with his `422` message). Test file (comment 7226830923): `ai-service/tests/fixtures/sample_syllabus.pdf` (2 pages, a Computer Networks syllabus), added with his document upload PR, with the question "What percentage of the final grade is the midterm exam, and which chapters does it cover?". His `422` messages are one plain sentence under 150 characters, e.g. "This PDF is password-protected. Please remove the password and upload it again." (others: over 100 pages, no readable text, OCR not available, corrupted or unsupported file).

## Changelog

**v0.5 (2026-11-27)**, agreed for Sprints 3 and 4 (drafted by Person S on 2026-11-25 for Sprint 3, Sprint 4 decisions added on 2026-11-26):
- Study plans: request limits (`422`), `study-plans/current` returns only the confirmed plan, proposed plans expire after 24 h (`410`), `DELETE study-plans/{id}` discards a proposed plan, `StudyPlan` gains `start_date`/`end_date`, and session rules (no overlaps, inside free times, before the deadline).
- New section Free times: `GET`/`PUT availability` with weekly slots in local time.
- Open questions 2–6 added.
- Backend decisions (v0.5) by Person S: questions 2–4 as drafted, optional `estimated_minutes` on tasks, and the backend schedules while the AI advises (new decision 7; `generate` no longer answers `503` when the AI is down). Open questions narrowed to 1 and 5 (Person Z).
- 2026-11-26 (backend): sessions last at least 30 minutes, unless the whole task needs less, and never leave a rest under 30 minutes (no 15-minute leftovers). No change to the wire format.
- 2026-11-26 (backend): decisions 8 (chat side of the AI call confirmed as built) and 9 (demo on a local network with a demo build of the app), taken for Person J. No change to the wire format.
- 2026-11-26 (backend): new section [Backend decisions (Sprint 4)](#backend-decisions-sprint-4-2026-11-26), taken for Person J: storage, upload checks, 50 documents per student (`409`), processing and its limits, delete (`404` for an unknown id), access, the explicit document list sent to the AI, `assistant/ask` rules, document extraction as a job, MCP `list_documents`; new open question 6 (Person Z).
- 2026-11-26 (app): the task form sends `estimated_minutes` on create and edit, and `null` to clear it. Not part of the proposal confirm body. No change to the wire format.
- 2026-11-27 (backend): Sprint 4 built as decided. Decision 9 changed: every proposal from a document gets the requested document as `source_document_id`. Citation `page` is for PDF only. The internal calls are written down as the backend calls them. Decided for Person J: his #45–#52 extras aren't added now, his review isn't required, and the demo runs on Person S's laptop (v0.5 decision 9). Open question 6 narrowed. No change to the app's wire format.
- 2026-11-27: v0.5 agreed for Sprints 3 and 4. The status line and the Sprint 3 and 4 section titles no longer say "proposal"; what is still open stays in [Open questions](#open-questions-v05). No change to the wire format.
- 2026-11-27: Person Z's answers on issue #9 (comment 7225746100) recorded. Open question 6 settled: his side of the document calls as built, OCR only for images in Sprint 4 (a vision model may follow in Sprint 5), `nomic-embed-text` embeddings, `ask`/`chat` within 75 s, and his dates and demo needs. Web citations (open question 1) are left out of Sprint 4. Open question 5: his PR is planned by 2026-11-30. No change to the wire format.
- 2026-11-27: Person Z's full reply on issue #9 (comment 7226830923) recorded. Open question 5 settled: plan-advice as the backend calls it, `tasks: []` or `503` for no advice, his 50 s limit, plain-text `summary` and `rationale`. Open question 6 gains his test PDF and `422` messages. No change to the wire format.
- 2026-11-28: wording brought in line with what is built: the MCP tools and internal calls added in Sprints 3 and 4 are listed under Architecture, every document extraction is called asynchronous under Conventions, `source_document_id` as set since Sprint 4, the last "v0.5 proposal" labels removed, the free-times storage note updated, and the plan-advice request lists task status and free times. No change to the wire format.

**v0.4 (2026-11-24)**, after Person J's answers in issue #3 and Person Z's in issue #9:
- Deadlines: new `due_date` (`"YYYY-MM-DD"`) for date-only deadlines on Task, TaskCreate, TaskUpdate, ProposedTask and the confirm body. The backend computes `due_at` from it. `null` clears it on PATCH.
- New `category` (`assignment|exam|project|quiz|presentation|other`, default `other`) on the same types.
- `tasks/extract` response: `warnings`.
- Confirmed: timestamps always UTC with `Z`, `X-Timezone` (UTC fallback), PATCH `null` clearing, auth rules (password 8–128, `full_name` 2–100, `409`, `users/me` after login, no logout), the 2000-character chat limit, `404` for an unknown conversation, UUID message ids.
- Recorded what the AI fills in for the MVP, and that the confirm body keeps the student's edits.
- Web-source citations proposed (`source`, `url`). (proposal)
- Conventions: enum values must be exactly the listed lower-case strings in requests and responses.
- Person J's full answers recorded: login and token, PATCH, time zone, Jobs (shape OK, 24 h retention), transactional confirm, the v0.2 decisions, chat latency (5–15 s, 15–45 s with documents) and the local test date.
- Jobs: agreed. `tasks/extract` for a large document returns `202 Job`; text stays synchronous.
- Open questions renumbered: 5 answered, new ones on the confirm body, `tasks/extract` names, date-only PATCH, the chat endpoint, web citations, conversation memory, the backend's enum values and extraction jobs.
- 2026-11-25: AI permissions agreed in issue #9. The AI's MCP tools read tasks and create proposals only; updates and deletes are text suggestions, and proposed changes are postponed until after the MVP. Open question 9 narrowed to the tool payloads.
- 2026-11-25: `create_proposed_task` dropped: the AI's MCP tools are read only (`list_tasks`, `get_task`), and proposals come back in the AI service's answers. Recorded the agreed backend ⇄ AI calls (shared proposal fields, capitalized categories lower-cased by the backend, 10 messages of history). Open questions 1, 2, 6, 7 and 9 updated.
- 2026-11-25: backend decisions recorded (new section [Backend decisions](#backend-decisions-v04-2026-11-25)): date-only PATCH, conversation expiry (7 days), `client_message_id` replay, the empty-`content` rule, every document extraction as a job with `GET tasks/extract/{id}`, the 20,000-character text limit, `503` cases for `tasks/extract`, and the confirm error order (`404` > `409` > `410`). The web citation shape is accepted by the backend. Only web citations remain open (Person Z). Status: agreed for Sprint 2.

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
