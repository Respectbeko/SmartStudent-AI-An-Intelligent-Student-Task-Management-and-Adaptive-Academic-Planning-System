# Sprint 2 review: demonstration of the working increment

**Status: done.** The team held the demo on 2026-11-27 (see "Demo session" below).

**Sprint goal:** students can manage tasks in the Android app and create tasks from natural language.
**Planned deliverable:** a working Android task manager with LLM-powered task creation and initial MCP integration.

## What the increment contains

| Area | Done in Sprint 2 | Pull requests |
|---|---|---|
| App (Person S) | Task list, create, detail, edit, delete and status changes; form validation and error states; sign-in and registration; AI chat with delivery states, Retry and the proposed-task review sheet; network repositories for tasks and chat; pull-to-refresh | #4, #6, #8, #18, #19, #21 |
| Backend (Person J) | Auth; task CRUD stored in PostgreSQL; date and field validation; proposal confirm; `tasks/extract`; chat endpoints with stored conversations; read-only MCP tools (`list_tasks`, `get_task`); API and MCP authorization tests | #16, #17, #20, #22, #23 |
| AI service (Person Z) | Task extraction (titles, dates, priorities), structured-output validation, tests for ambiguous and invalid requests, chat routing (task list over MCP, task proposals, generated answers), internal key check | #32, with review fixes #35–#38 |
| Contract | API contract v0.3.1 and v0.4 (`due_date`, `category`) | #5, #11 |

**Finished after the sprint end:** "Integrate the LLM into the backend workflow" and "Connect the orchestration layer to the MCP client" (Person Z) reached `main` on 2026-11-26 (#32, #35–#38). The backend now gets real answers from `/internal/v1/chat` and `/internal/v1/extract-tasks`, so the demo can use the real AI service.

## Demo script

Run it on one laptop with the Android emulator. It takes about 15 minutes.

1. **Backend** (from `backend/`, see `backend/README.md` → "Setup"): `docker compose up -d`, `alembic upgrade head`, `uvicorn app.main:app --host 0.0.0.0 --port 8000`. Check <http://localhost:8000/api/v1/health>.
2. **AI service** (from `ai-service/` on `main`, see `README.md` → "Local Setup & Running"): Ollama running with `qwen2.5:3b` (`ollama pull qwen2.5:3b`). Copy `.env.example` to `.env` and set `INTERNAL_API_KEY` to the backend's value. Start it with `.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001`. Send one chat message before the demo: the model's first load can take up to a minute.
3. **App:** build the debug app with `USE_BACKEND = true` (in `android/app/build.gradle.kts`, demo build only; don't commit the change) and install it on the emulator.
4. Show, in this order:
   1. Register a new student, then sign out and sign in again.
   2. Create a task with a course, priority and deadline. Show a validation error (empty title).
   3. Open the task, edit it, mark it as started, then as done, then reopen it.
   4. Delete a task (with the confirmation dialog).
   5. In chat, write "I have a math exam next Friday and a physics report due Monday". Review the proposed tasks, edit one, untick one, and confirm. The confirmed tasks appear in the task list. **The AI proposes, the student decides.**
   6. Continue the same conversation (the AI gets the history).
   7. Stop the AI service and send a message: the app shows "Not sent" with Retry.
   8. Create a task through the API docs page (`/api/v1/docs`) and pull to refresh in the app.
   9. MCP: show the backend tests for `list_tasks` and `get_task`, including the authorization tests (`pytest tests/test_mcp.py`).

## Evidence so far

A full run of this script against `main` (`f65a497`) passed on 2026-11-25, with PostgreSQL 17 and a stand-in AI service. Register, chat in new and continued conversations, editing and confirming proposals, the AI timeout (`503` → "Not sent" → Retry), an expired conversation, `tasks/extract`, and pull-to-refresh all worked. Task create, edit, status, delete and sign-in errors had passed earlier the same day. No bugs were found.

That run was a test, not a demo to the team or the supervisor.

## Demo session (fill in)

| | |
|---|---|
| Date | 2026-11-27, online on Microsoft Teams (screen share) |
| Attendees | Person S, Person J, Person Z |
| AI service used | real: `main` at `843114b`, Ollama with `qwen2.5:3b` |
| Shown | All 9 steps of the demo script, on the Android emulator against the backend on PostgreSQL 17. Person S presented the backend part for Person J. |
| Feedback | None |
| New backlog items | None |
