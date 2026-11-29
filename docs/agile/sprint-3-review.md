# Sprint 3 review: multi-agent study planning

**Status: done.** The team held the demo on 2026-11-29, together with the Sprint 4 demo (see "Demo session" below).

**Sprint goal:** use cooperating agents and MCP tools to generate a basic study plan.
**Planned deliverable:** a working study-planning workflow using multiple agents and MCP tools.

## What the increment contains

| Area | Done in Sprint 3 | Pull requests |
|---|---|---|
| App (Person S) | Plan tab: free-times editor, new-plan form (period, daily limit, chosen tasks), generating view with job polling, suggested plan with sessions, AI summary and per-session reasons, unscheduled tasks with reasons, Confirm and Discard; Dashboard "Today's study sessions"; estimated time in the task form; a sample planner that follows the backend's rules (used while `USE_BACKEND` is `false`); large-font layout fixes | #25, #29, #30, #31 |
| Backend (Person J) | Study plans, jobs and weekly free times; its own scheduler (free times, 90-minute sessions with 15-minute breaks, daily limit, deadlines, no session under 30 minutes); the AI's advice is used only if it loses no deadline time; plans without the AI when it's down; MCP `get_availability`; scheduling limitations documented; reasons when nothing of a task fits | #24, #26, #27, #28, #67 |
| AI service (Person Z) | `POST /internal/v1/plan-advice` (order, total minutes and a reason per task, plus a summary) with an Ollama JSON schema and checks on the model's texts; MCP client `get_availability`; the chat runs as a multi-agent workflow (Task, Planning and Reply agents with a shared workflow state), where "Help me plan my week" hands the open tasks from the Task Agent to the Planning Agent | #64 (with #65, #66), #70, #71 |
| Contract and docs | API contract v0.5 for study plans, jobs and free times; Sprint 3 and 4 design docs aligned with it | #25, #29, #53 |

## Blockers and defects

**Blockers**

| Blocker | How it was handled |
|---|---|
| The shape of the plan-advice call wasn't agreed when the backend was built | The backend's side was written into contract v0.5 and proposed on #9. Person Z answered on #9 (comment 7226830923) and built it as the backend calls it. |
| Person J left the Sprint 3 backend questions open | He agreed that Person S decides them. The decisions are in contract v0.5 (PR #29) and on #3. |
| Person Z couldn't start the backend on his machine, so he couldn't test the whole chain himself | The live end-to-end runs were done on Person S's laptop. Setup steps were sent to him on #9 (comment 7238981956). Still open. |
| The AI part of the study plan arrived at the end of the sprint (#64 opened 2026-11-28) | Reviewed and fixed the same day (#65, #66, #70). The multi-agent workflow was built in #71. |

**Defects found and fixed**

| Defect | Found by | Fixed in |
|---|---|---|
| No break between sessions in touching or close free times; a job reported failed could still be saved as succeeded | backend bug check, 18,000 random plans | #28 |
| Sessions shorter than 30 minutes | backend review | #26 |
| The app's sample planner ignored the estimate, had no breaks across free times, and made 15-minute pieces | app bug check | #30 |
| "From/To" dates and tab labels broke at font scale 2.0 | app large-font check | #31 |
| Plan advice: a `null` daily limit was rejected, bad model output came back as a `200`, `minutes: Infinity` crashed | review of #64 | #65 |
| Plan advice: wrong deadlines in the reasons, tasks left out, per-session instead of total minutes | live run on `qwen2.5:3b` | #66 |
| Plan advice: 15 minutes for a high-priority midterm, "mid priority" for a high task | live run | #70 |
| "Nothing fit" reason said "no free time was left" although free time was there | final Sprint 3 bug check | #67 |
| Chat: "I also have a quiz on Friday" gave no proposal | live run of #71 | #72 |
| Chat: the model added a meaningless warning next to a correct proposal | live run of #72 | #73 |
| Flaky tests: document processor thread test, proposal review UI test | test runs | #63, #69 |

## Review and test evidence

- **Code review:** Person S reviewed Person Z's #64, and the findings became #65 and #66. Person Z reviewed #66 before merging it into his branch. Person S also ran bug checks of the backend (2026-11-26, 2026-11-28), the app (2026-11-26, 2026-11-28) and the AI service (2026-11-28, live). Most other PRs were merged after tests and these checks but without a second reviewer. #71–#73 change Person Z's code and wait for his review (#9, comment 7238981956).
- **Tests on `main` (`86ed26b`):** backend 478 (SQLite), app 318 unit tests and 36 UI tests, AI service 478 (20 of them on the real model with `pytest -m ollama`).
- **Live runs:**
  - The plan flow on the emulator against the real backend (2026-11-26). It checked free times, the new-plan form, generating, the suggested plan, Discard, Confirm and today's sessions on the Dashboard. No 5xx errors.
  - Plan advice through the backend with the real AI service and Ollama (2026-11-28). Every task was covered for 4, 8 and 12 tasks, in 2.6–7.2 s.
  - The chat's planning handoff end to end: backend → AI service → MCP `list_tasks` and `get_availability` → Ollama. Answers in 1.8–2.4 s, in deadline order, with true reasons.
- **Accessibility:** keyboard navigation through the plan screens, and font scale 2.0. A full TalkBack pass by hand is still open.

## Demo script

Run it on one laptop with the Android emulator. It takes about 15 minutes.

1. **Backend** (from `backend/`, see `backend/README.md` → "Setup"): `docker compose up -d`, `alembic upgrade head`, `uvicorn app.main:app --host 0.0.0.0 --port 8000`. Check <http://localhost:8000/api/v1/health>.
2. **AI service** (from `ai-service/` on `main`): Ollama running with `qwen2.5:3b`. Copy `.env.example` to `.env`, set `INTERNAL_API_KEY` to the backend's value, then start it with `.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001`. Send one chat message before the demo, because the model's first load can be slow.
3. **App:** build the debug app with `USE_BACKEND = true` (in `android/app/build.gradle.kts`, demo build only; don't commit the change) and install it on the emulator.
4. Show, in this order:
   1. Sign in. Create three or four tasks with deadlines, one of them with an estimated time.
   2. **Free times:** in the Plan tab, open the free-times editor, add a few weekday evenings and save.
   3. **New plan:** choose the period, a daily limit and the tasks, and start it. The generating view waits for the job.
   4. **Suggested plan:** show the AI's summary, the sessions per day with the AI's reason for each, the breaks, and any unscheduled task with its reason. **The AI proposes, the student decides.**
   5. Confirm the plan. The Dashboard shows today's study sessions.
   6. **Multi-agent chat:** in the Assistant tab, write "Help me plan my week". The Task Agent reads the open tasks over MCP and hands them to the Planning Agent, which reads the free times over MCP and suggests an order. The reply says nothing was saved and points to the Plan tab.
   7. Write "Help me plan my week. I also have a chemistry quiz on Friday": the quiz comes as a proposal, and the order is for the saved tasks.
   8. Stop the AI service and make another plan: it's made without the AI ("Made without the AI assistant…"), and no deadline is lost.
   9. Tests: `pytest tests/test_mcp.py` in `backend/` (including `get_availability`) and `pytest tests/test_agent_workflow.py` in `ai-service/`.

## Demo session (fill in)

| | |
|---|---|
| Date | 2026-11-29, online on Microsoft Teams (screen share), together with the Sprint 4 demo |
| Attendees | Person S, Person J, Person Z |
| AI service used | real: `main` at `2b20d87`, Ollama with `qwen2.5:3b` and `nomic-embed-text` |
| Shown | All 9 steps of the demo script, on the Android emulator against the real backend and AI service on Person S's laptop. |
| Feedback | None |
| New backlog items | None |
