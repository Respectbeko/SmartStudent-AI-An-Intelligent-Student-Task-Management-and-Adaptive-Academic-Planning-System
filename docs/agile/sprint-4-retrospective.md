# Sprint 4 retrospective

**Status: final.** Person S, Person J and Person Z added their rows below and agreed on the actions.

**Sprint:** 4, RAG and academic assistant (about 2026-11-27 to 2026-11-29).
**Result:** the app and backend parts were on `main` on 2026-11-27 (#56, #57, with fixes #60, #61, #63). The AI part was opened on 2026-11-28 (#79, #80), checked live, fixed (#81, #82) and merged on 2026-11-29. The deliverable, a RAG-based academic assistant in the Android app, works end to end with the real models.

## What went well
- **The AI part came early.** Person Z opened both document PRs on 2026-11-28, about a week before his planned dates (12-04 and 12-08). Last sprint the AI part arrived on the last day.
- **The contract came first again.** The internal document calls were written into contract v0.5 from the backend's side and agreed on #9 before the AI service was built. The two sides fit without a wire change.
- **Bug checks before and after merge.** Two bug checks each on the app and the backend found eight real defects, most of them before merge. Each fix came with a test that fails without it.
- **Model answers are checked, not trusted.** Live runs and a benchmark of 16 questions × 5 found that the model called related facts answers. Since #82, an answer counts only with a quote from the documents: 0 of 80 wrong, down from 26.
- **End-to-end testing in the app.** The whole flow (upload, ask, chat, delete) ran on the emulator against the real backend and AI service, with no server errors.

## What didn't go well
- **Fixes to a teammate's code were merged without his review.** #81 and #82 change Person Z's code. #82 was merged a minute after it was opened. This was a Sprint 3 action.
- **#7 wasn't checked at mid-sprint.** Person Z's and the Agile items were still unticked at the end of the sprint.
- **Person Z still couldn't run the whole chain himself** (to confirm). Every live check happened on Person S's laptop again.
- **No demo was booked during the sprint.** The Sprint 3 and Sprint 4 demos were held together only after the sprint, on 2026-11-29.
- **The small model needs a lot of guarding.** `qwen2.5:3b` copied the whole syllabus into one field until the 300 s timeout, invented priorities and weeks, and answered with related facts. Each needed a schema limit or a check in code.

## Last sprint's actions

| Action | Followed? |
|---|---|
| Push AI service work as a draft PR at least every two days | Partly: the PRs came early, but as finished PRs, not drafts |
| Get the backend running on Person Z's machine; a 15-minute live smoke check mid-sprint | Open (to confirm with Person Z) |
| Check each #7 item against `main` at mid-sprint | No |
| Don't merge into a teammate's branch while commits are still being added | Yes: #81 was finished before it went into #80 |
| Have a teammate review PRs that change someone else's code before merge | No: #81 and #82 |
| Test new prompts live on `qwen2.5:3b` before opening the PR | Yes: #80 had 22 live tests; #82 was benchmarked live |
| Add a "run without PostgreSQL" (SQLite) quick start to `backend/README.md` (Person J's row) | No |

## Actions for the next sprints

| Action | Owner | Check |
|---|---|---|
| Wait for the code owner's review before merging a PR that changes their area, or agree on a review deadline in the PR | everyone | PR reviews |
| Check every #7 item against `main` at mid-sprint and at the end, and ask the owner straight away when one isn't clear | Person S | #7 |
| Book the Sprint 5 demo date at the start of Sprint 5 | team | #7 |
| Use the same quote check in chat as in Ask, and list sources with the best match first | Person Z | AI tests |
| Add the SQLite quick start to `backend/README.md`, then run the backend on Person Z's machine with it | Person J, Person Z | #9 |
| Warm up or check the embedding model at startup or before live demos, and run a contract smoke test against the backend early in Sprint 5 | Person Z | AI tests, #9 |

## Team additions

| Person | Went well | Didn't go well | Suggested action |
|---|---|---|---|
| Person S | All Sprint 4 app items are on `main` (#56, #61). The sample documents let the whole Documents tab be built and tested before the backend and AI service were ready. Bug checks found five app defects before merge and one after (#61). The end-to-end run on the emulator against the real backend and AI service passed with no errors. 318 unit tests, 36 UI tests, lint clean. | The app still uses fakes by default (`USE_BACKEND` is `false`), so the documents flow has been seen against the real services only in test builds. The TalkBack pass by hand is still open. Task extraction from a document is supported by the backend but has no screen. | Decide `USE_BACKEND` with the Sprint 5 demo build. Do the TalkBack pass before the final demo. |
| Person J | All Sprint 4 backend items are on `main` (#57, #60, #63), 478 tests on SQLite and PostgreSQL. Uploads are checked by content, not by name, and are streamed with a size cap. Every document call is scoped to the student, deletion on the AI side is retried until it succeeds, and waiting documents are picked up again after a restart. The backend worked against a stand-in AI service until the real one was ready. | Two bugs were found only after merge (#60): DOCX citations with pages, and queue time counted towards the 15-minute limit. A flaky test needed its own fix (#63). Backend PRs were merged without a second reviewer again. The SQLite quick start from last sprint's action wasn't written. | Write the SQLite quick start first thing in Sprint 5. Run the integration tests against the real AI service in Sprint 5, and add the testing and architecture sections to `backend/README.md`. |
| Person Z | The full RAG ingestion and Q&A pipeline came on schedule: `POST /internal/v1/documents`, `DELETE /internal/v1/documents/{document_id}`, `POST /internal/v1/ask`, chat grounded in documents, and `document_id` in `POST /internal/v1/extract-tasks`. Each student's data is kept apart in ChromaDB, and the status and excerpt fields match `backend/app/ai_client.py`. 92 new automated tests, 570 in all, including live `nomic-embed-text` and `qwen2.5:3b` runs. | A few ChromaDB edge cases came up late, during integration testing: chunk IDs must be unique across the whole collection (across students), a filter with more than one condition needs a single `$and`, and the first `nomic-embed-text` embedding call is slow on a cold start. | Add an embedding model warm-up or preflight check at startup or before live demos. Run a quick contract smoke test against `backend/` early in Sprint 5, when the Document Agent joins the multi-agent workflow. |

**Agreed on:** 2026-11-29 by Person S, Person J and Person Z.
