# SmartStudent AI: API contract (Android ⇄ Backend)

**Status:** Draft v0.1 (Sprint 1), proposed by the Android team (Person S) for the backend team (Person J) to review.
**Source of truth on the Android side:** `android/app/src/main/java/com/smartstudent/ai/data/remote/` (`dto/` and `api/`). The tests in `android/app/src/test/.../data/remote/` lock this format, so please raise changes here rather than diverging silently.

Sections marked **Sprint 2** are needed first. Sprint 3 and 4 sections are early proposals and can change.

## Conventions

| Topic | Agreement |
|---|---|
| Base URL | `{host}/api/v1/`. The Android emulator reaches a local server at `http://10.0.2.2:8000/api/v1/`. |
| JSON | `snake_case` keys, UTF-8. The app ignores unknown fields, so adding fields is never breaking. Removing or renaming fields is breaking. |
| IDs | Strings (UUIDs recommended). |
| Timestamps | ISO-8601 with a UTC offset, e.g. `"2026-11-20T21:00:00Z"`. Postgres `timestamptz` plus Pydantic `datetime` produces this. The app converts to the phone's local time. |
| Dates | ISO-8601 calendar date, e.g. `"2026-11-17"`. |
| Enums | Lower-case strings, exactly as listed below. An unknown value falls back to a default in the app. |
| Auth | `Authorization: Bearer <access_token>` on every endpoint except `health`, `auth/register` and `auth/login`. A missing or expired token returns `401`. |
| PATCH | Only fields present in the body change. The app never sends `null` to mean "clear this field". |
| Errors | FastAPI defaults: `{"detail": "Human readable message"}` for `HTTPException`, and the standard `422` list `{"detail": [{"loc": [...], "msg": "...", "type": "..."}]}` for validation. The app shows `detail` (or the joined `msg` values) to the user, so please write them for students, not developers. |
| Status codes | `200` OK, `201` created, `202` accepted (async processing), `204` no content, `400/422` invalid input, `401` unauthenticated, `404` not found or not owned by the caller, `409` conflict, `413/415` bad upload, `5xx` server error. |
| Secrets | The app holds no API keys. All LLM, agent, RAG and MCP access happens server-side. |
| Timeouts | The app waits up to 90 s for a response (study-plan generation and RAG answers can be slow). |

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

## AI chat (Sprint 2)

| Method | Path | Body | Response |
|---|---|---|---|
| POST | `chat/messages` | `{"message": "…", "conversation_id": "c1"}`. Omit `conversation_id` to start a new conversation. | `200 {"conversation_id": "c1", "reply": ChatMessage}` |
| GET | `chat/conversations/{id}/messages` | | `200 [ChatMessage]`, oldest first |

ChatMessage: `{"id": "m2", "role": "user | assistant", "content": "…", "created_at": "…"}`

The backend relays messages to the LLM layer (Person Z) and can use the user's tasks as context.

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
  ]
}
```

## Documents and academic assistant (Sprint 4, proposal)

| Method | Path | Body | Response |
|---|---|---|---|
| POST | `documents` | multipart/form-data with a single part named `file` (`application/pdf`) | `202 Document` with `status: "processing"` · `413` too large · `415` not a PDF |
| GET | `documents` | | `200 [Document]`, newest first |
| GET | `documents/{id}` | | `200 Document` (the app polls this until `ready` or `failed`) |
| DELETE | `documents/{id}` | | `204` |
| POST | `assistant/ask` | `{"question": "…", "document_ids": null}` (`null` means all ready documents) | `200 Answer` |

```json
// Document
{"id": "d1", "filename": "os-lecture-7.pdf", "status": "processing | ready | failed",
 "page_count": 42, "error_message": null, "uploaded_at": "…"}   // page_count and error_message are nullable

// Answer: "insufficient_evidence" is a normal 200 response, not an error
{
  "status": "answered | insufficient_evidence",
  "answer": "Round-robin scheduling assigns each process a fixed time quantum…",  // null when insufficient_evidence
  "citations": [
    {"document_id": "d1", "document_name": "os-lecture-7.pdf", "page": 12,
     "excerpt": "Each process gets a small unit of CPU time (time quantum)…"}
  ]
}
```

## Open questions for Person J / Person Z

1. Auth: is JSON login acceptable, or do you prefer FastAPI's `OAuth2PasswordRequestForm` (form-encoded)? Do we need refresh tokens, or is a long-lived access token enough for the demo?
2. Should tasks support AI-generated **subtasks** (mentioned in the README)? If so, we'll add `subtasks: [{id, title, done}]` to Task plus a `POST tasks/{id}/subtasks/generate` endpoint.
3. Study-plan generation: is a synchronous call that takes under 90 s realistic, or should it be a job (`202` plus polling) like document processing?
4. Maximum PDF size and page count?
5. Pagination: the proposal assumes a student has at most a few hundred tasks and returns them all. Is that OK?
