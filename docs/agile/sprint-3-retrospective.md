# Sprint 3 retrospective

**Status: draft.** Person S, Person J and Person Z have added their rows below; the team still has to agree on the actions.

**Sprint:** 3, multi-agent study planning (about 2026-11-25 to 2026-11-28).
**Result:** the app and backend parts were on `main` by 2026-11-26. The AI part followed on 2026-11-28: plan advice (#64 with #65 and #66, then #70) and the multi-agent chat workflow (#71), plus two chat fixes (#72, #73). The deliverable, a study-planning workflow using multiple agents and MCP tools, works end to end with the real model.

## What went well
- **The contract came first again.** Contract v0.5 described study plans, jobs, free times and the plan-advice call before anyone built them. The app ran on its sample planner, and the backend planned without the AI, until the AI part was ready.
- **The backend owns the rules.** The AI only advises (order, minutes, reasons); the backend's scheduler places the sessions and rejects advice that would lose deadline time. Weak AI answers made plans worse in places, but never broke one.
- **Random and live testing found real bugs.** 18,000 random plans found the missing breaks across touching free times (#28). Live runs on `qwen2.5:3b` found wrong deadlines in the AI's reasons, left-out tasks and 15-minute estimates (#66, #70). The model is now checked in code instead of trusted.
- **Bug checks at the end of the sprint.** Backend, app and AI service were each checked again on 2026-11-28, and the small issues found were fixed in their own PRs (#67, #68, #69, #72, #73).
- **One of last sprint's actions helped.** The plan-advice shape was agreed on #9 before the backend relied on it (Person J's action: "agree on the AI service's request and response shapes with Person Z").

## What didn't go well
- **The AI part came at the very end again.** `/plan-advice` was opened as a PR on the last day (#64), and the two multi-agent items in #7 weren't built until a status check found them missing (#71). Last sprint's action "push work in progress as a draft PR every two days" wasn't followed.
- **Person Z couldn't run the backend.** He couldn't test the whole chain himself, so every live check happened on Person S's laptop.
- **PRs into a teammate's branch got tangled.** #65 was merged while a second commit was still being added, so that commit had to go into a new PR (#66).
- **Merges without a second reviewer.** Most PRs were merged after tests and bug checks only. #71–#73 change Person Z's code and were merged before he reviewed them.
- **No demo or retrospective was booked at sprint planning,** although that was a Sprint 2 action. Both are being done after the sprint.
- **Small-model limits cost time.** `qwen2.5:3b` copies examples from the prompt, misstates dates and priorities, and leaves out list items unless a JSON schema forces them.

## Actions for the next sprints

| Action | Owner | Check |
|---|---|---|
| Push AI service work as a draft PR at least every two days | Person Z | open PRs on GitHub |
| Get the backend running on Person Z's machine and do a 15-minute live smoke check across app, backend and AI service mid-sprint | Person Z, Person S | #9 |
| Check each #7 item against `main` at mid-sprint, not only at the end | team | #7 |
| Don't merge a PR into a teammate's branch while commits are still being added; say "ready to merge" in the PR first | everyone | PR comments |
| Have a teammate review PRs that change someone else's code before merge | everyone | PR reviews |
| Treat model output as untrusted and test new prompts live on `qwen2.5:3b` before opening the PR | Person Z | PR description |

## Team additions

| Person | Went well | Didn't go well | Suggested action |
|---|---|---|---|
| Person S | All Sprint 3 app items are on `main` (#25, #29, #30, #31). The app's sample planner let the whole plan flow be built and tested before the backend and the AI were ready. The emulator run against the real backend on 2026-11-26 found no bugs. The keyboard check and font scale 2.0 found two layout bugs, fixed in #31. 318 unit tests and 36 UI tests. | The sample planner had drifted from the backend's rules (it ignored the estimate, had no breaks across free times, made 15-minute pieces) until #30. The app still uses fakes by default (`USE_BACKEND` is `false`), so the AI's plan advice has been seen in the app only in demo builds. One UI test was flaky (#69), and a TalkBack pass by hand is still open. | Keep the sample planner covered by the same rule tests as the backend's planner. Decide `USE_BACKEND` with the Sprint 5 demo build, and do the TalkBack pass before the final demo. |
| Person J | All Sprint 3 backend items are on `main` (#24, #26, #27, #28), each with tests (478 backend tests now). The scheduler owns the rules: it follows the AI's order only if no deadline time is lost, and plans without the AI when it's down. 18,000 random plans found the missing breaks across touching free times the day after the planner was merged, and seeded random plans are now part of the tests. Scheduling limitations are documented in `backend/README.md` (#27). `get_availability` is read only. | The break and short-session bugs were found only after the first planner PR was merged (#26, #28). Backend PRs were merged without a second reviewer again. The AI's advice could only be tested live at the end of the sprint. The "nothing fit" reason was misleading until #67. Person Z couldn't start the backend on his machine. | Add a "run without PostgreSQL" quick start (SQLite) to `backend/README.md` so teammates can run the backend in a few minutes. Ask a teammate to review each backend PR, and run the random-plan test before opening a planner PR. |
| Person Z | Plan advice (`POST /internal/v1/plan-advice`) and the MCP client's `get_availability` are on `main`, matching contract v0.5 and `backend/app/ai_client.py`. Keeping the AI's advice apart from the backend's own scheduler made the integration predictable, and a plan still comes out when Ollama is slow or down. The chat runs as a multi-agent workflow (Task, Planning and Reply agents with a shared state), with the "plan my week" handoff next to listing tasks and proposals. Strict JSON schemas, minimum minutes by priority (high 180, medium 120, low 60), a fixed fallback order and checks on the reasons and summary keep `qwen2.5:3b` from making up dates, numbers or priorities. Close PR reviews and live runs on `qwen2.5:3b` found edge cases early: a `null` daily limit, tasks left out of longer lists, made-up reasons. 478 AI service tests, including live Ollama checks; `ai-service/README.md` and `docs/agent_workflow.md` updated. | The first prompts used loose JSON mode; strict JSON schemas and the checks on the model's texts came later. Setting up PostgreSQL locally (PATH, database) slowed down full end-to-end runs of the backend and the AI service on my machine. | Finish the local backend database setup (`DATABASE_URL`, PostgreSQL on the PATH) so I can run full end-to-end tests myself. For the Sprint 4 RAG pipeline, use strict schema checks and live checks on `nomic-embed-text` and `qwen2.5:3b` from the start. |

**Agreed on:** (date and names, once the team agrees)
