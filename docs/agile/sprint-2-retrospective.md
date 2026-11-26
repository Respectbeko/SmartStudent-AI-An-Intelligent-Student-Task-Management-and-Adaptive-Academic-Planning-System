# Sprint 2 retrospective

**Status: draft by Person S.** Person J and Person Z: please add your own points, change anything you disagree with, and agree on the actions. Tick "Complete a sprint retrospective" in issue #7 after that.

**Sprint:** 2, task management and LLM (about 2026-11-21 to 2026-11-25).
**Result:** the app and backend parts are done and on `main`. The AI service part is not merged yet (PR #32), so chat and natural-language task creation only work with a stand-in AI service.

## What went well
- **The contract came first.** `docs/api-contract.md` (v0.3.1, then v0.4) let the app and the backend be built in parallel. The app ran on in-app fakes until the backend was ready.
- **Questions were asked in writing.** Issues #3 (backend) and #9 (AI service) collected the open questions, and the answers went back into the contract.
- **Small pull requests with tests.** Each feature came in its own PR (#4 to #23), with unit and UI tests on the app and API/MCP tests on the backend (273 backend tests, also on PostgreSQL 17).
- **The end-to-end test passed.** On 2026-11-25 the app worked against the real backend with no bugs found.
- **Clear safety rule.** "The AI proposes, the student decides": AI tasks are only saved through the explicit confirm endpoint.

## What didn't go well
- **The AI service was integrated late.** The backend and app were ready on 2026-11-25, but `/internal/v1/chat` and `/internal/v1/extract-tasks` weren't on GitHub during the sprint. Two of Person Z's items and part of the deliverable carried over.
- **Work stayed on laptops.** AI service code was developed locally and pushed only at the end (PR #32). Nobody else could try it or review it during the sprint.
- **Slow answers on issues.** Some questions on #3 and #9 waited a day or more, and a few are still open. The joint review proposed for 2026-11-25 had no agreed time.
- **Backend rework.** The first backend foundation (PR #10, #12) didn't match contract v0.4, so it was rebuilt (PR #13, then #14) before Sprint 2 backend work could start.
- **No demo or retrospective meeting** was held during the sprint itself.

## Actions for the next sprints

| Action | Owner | Check |
|---|---|---|
| Push work in progress as a draft PR at least every two days | everyone | open PRs on GitHub |
| Merge PR #32 (after review) and repeat the end-to-end test with the real AI service | Person Z, Person S | test record in the Sprint 2 review |
| Answer issue questions within one working day, or say when you will | everyone | #3, #9 |
| Book the sprint demo and the retrospective at sprint planning, not at the end | team | dates in #7 |
| Check a new endpoint against the contract before building it | Person J | PR description |

## Team additions (fill in)

| Person | Went well | Didn't go well | Suggested action |
|---|---|---|---|
| Person S | | | |
| Person J | All Sprint 2 backend items are on `main`, each with tests (273, also on PostgreSQL 17). The answers on #3 fixed the contract early (`due_date`, `category`, PATCH `null`, `X-Timezone`). MCP tools are read only and check the student on every call. The server won't start without real secrets, so no default key can leak through GitHub. | The first foundation (PR #10, #12) was built before contract v0.4 was settled and had to be redone. Backend PRs were merged without a second reviewer. `localhost` URLs made each database connection on Windows take up to 30 s until they were changed to `127.0.0.1` (PR #23). `tasks/extract` and chat could only be tested against a stand-in AI service. | Agree on the AI service's request and response shapes with Person Z (#9) before building the backend side. A teammate reviews each backend PR before merge. |
| Person Z | | | |

**Agreed on (date):**
