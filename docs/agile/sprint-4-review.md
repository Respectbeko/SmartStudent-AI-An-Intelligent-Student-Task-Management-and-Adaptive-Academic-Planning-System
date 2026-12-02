# Sprint 4 review: RAG and academic assistant

**Status: done.** The team held the demo on 2026-11-29, together with the Sprint 3 demo (see "Demo session" below), and agreed on the retrospective actions.

**Sprint goal:** let students upload academic PDFs and ask questions grounded in their documents.
**Planned deliverable:** a RAG-based academic assistant integrated into the Android application.

## What the increment contains

| Area | Done in Sprint 4 | Pull requests |
|---|---|---|
| App (Person S) | Documents tab: upload through the system file picker (PDF, Word, Excel, PNG, JPEG, up to 10 MB), document list with processing status and polling, delete with a confirm dialog; "Ask your documents" with a document chooser, answers with their sources (file, page, excerpt) and a "Not enough information" message; the backend's reason shown when an upload is refused (`413`, `415`); sample documents and answers used while `USE_BACKEND` is `false` | #56, #61 |
| Backend (Person J) | Documents: streamed upload with a 10 MB cap, file type checked from the content, page and image-size limits, per-student access, one-at-a-time processing with the AI service, stale and waiting documents handled, deletion on the AI side with retries; `POST assistant/ask`; citations in chat replies; task extraction from a document as a job (`GET tasks/extract/{id}`); MCP `list_documents` (read only); migration `b72bc895bdca` | #57, #60, #63 |
| AI service (Person Z) | `POST /internal/v1/documents` and `DELETE …/{id}`: text from PDF pages, DOCX headings and paragraphs, XLSX rows, OCR of PNG/JPEG with Tesseract; chunks of 500 tokens with 100 overlap; `nomic-embed-text` embeddings in ChromaDB, every read and write scoped to the student; `POST /internal/v1/ask` and chat answers with citations; "not enough information" when the documents don't hold the answer; task extraction from a stored document | #79, #80 (with #81), #82 |
| Contract and docs | API contract v0.5 agreed for Sprints 3 and 4: `source_document_id`, citation `page` for PDFs only, the internal document calls as built, Person Z's answers (OCR only for images, `nomic-embed-text`, time limits, web citations left out) | #58, #59, #62 |

## Acceptance criteria

Checked against the Sprint 4 goal and items in #7 and the build order in `docs/rag_pipeline.md` §9.1, on `main` `2b20d87`.

| Criterion | Result | Evidence |
|---|---|---|
| A student can upload a PDF and see it in a list with its processing status | Met | End-to-end run 2026-11-29: upload through the picker, "Ready" in about 3 s |
| Other formats are accepted or refused with a clear reason | Met | DOCX, XLSX, PNG/JPEG accepted; type, size and page checks in backend tests; refusal reasons shown in the app (#61) |
| Answers are grounded in the student's documents and show their sources | Met | "How much is the midterm exam worth?" → "30% of the final grade" with the file, page and excerpt, in Ask and in chat |
| A question the documents don't answer gets "not enough information" instead of a guess | Met | "Who grades the lab reports?" → "Not enough information"; benchmark of 16 questions × 5 runs: 0 wrong after #82 (26 wrong before) |
| A student sees and searches only their own documents | Met | Backend access tests (another student's document is `404`); every ChromaDB query filtered by student; isolation checked end to end on 2026-11-29 |
| Deleting a document removes it everywhere | Met | Backend `204`, AI service `204`, no rows or chunks left |
| Text extraction and chunking (PDF, DOCX, XLSX, images) | Met | #79; OCR for images only, as agreed with Person Z (#9, 7225746100) |
| Embeddings and retrieval | Met | `nomic-embed-text`, ChromaDB, top 6 chunks, distance limit 0.75 |
| RAG connected to the agent workflow | Met | The chat's Reply Agent gets the document chunks and returns citations |
| An "Academic Agent" | Met | No separate agent class: Ask runs in `app/rag/qa.py`, and chat uses the Reply Agent with the document chunks |
| Approved academic search through MCP | Met as agreed | MCP `list_documents` (read only); the search itself runs through `assistant/ask` (contract v0.5) |
| Vision/OCR benchmark (`docs/rag_pipeline.md` §9.1 step 2) | Replaced | Person Z chose Tesseract OCR for images and no vision model (#9, 7225746100) |

## Blockers and defects

**Blockers**

| Blocker | How it was handled |
|---|---|
| The backend and app were ready (2026-11-27) before the AI service had any document endpoints | The app used its sample documents and the backend was tested with a stand-in AI service. Person Z then delivered on 2026-11-28, well before his planned dates (12-04 and 12-08). |
| The AI side of the document calls wasn't agreed when the backend was built | The backend's calls were written into contract v0.5 and sent to Person Z on #9 (7222748325, 7223863929). He built them as the backend calls them (7225746100, 7226830923). |
| Person Z couldn't run the backend on his machine (Sprint 3 action) | Open: to confirm with Person Z. The live end-to-end runs were again done on Person S's laptop. |

**Defects found and fixed**

| Defect | Found by | Fixed in |
|---|---|---|
| The debug log read every upload twice into memory; an error while reading a file could crash the app; an upload during a failed list load never showed | app bug check | #56, before merge |
| A DOCX or XLSX with `%PDF-` near its start was refused; an error could stop the document processor; chunks stayed on the AI service after a failed document | backend bug check | #57, before merge |
| DOCX citations had a page number (the contract says PDF only); a queued document could be failed after 15 minutes without ever being sent | second backend bug check | #60 |
| A refused upload showed a generic "unsupported file" message instead of the backend's reason | second app bug check | #61 |
| Flaky test: the document processor thread test failed about 1 in 5 runs | test runs | #63 |
| Task extraction from a document ran until the 300 s timeout; extracted tasks were all "other" with made-up priorities; a "not found" answer was marked as answered; one test used the real model and folder | review and live run of #80 | #81 |
| Ask counted a related fact as the answer ("Where is the final exam held?" → the exam's weight) | end-to-end run on `main` | #82 |
| A file deleted while the AI service was reading it stayed in the upload folder when the read then failed | Sprint 4 bug check on `main` (2026-12-01) | #84 |

**Known limits and feedback (not fixed)**

| Item | Area |
|---|---|
| Sources are listed in search order, so a page without the answer can come first (seen in Ask on 2026-11-29: page 2 above page 1) | AI service |
| In a held-out set, 5 of 75 answers were wrong, all the same Turkish question about the final exam date (the model invents a week) | AI service |
| Chat still uses the older "not found" check, not the quote check from #82 | AI service |
| `course` is never filled for tasks extracted from a document | AI service |
| `ai-service/requirements-dev.txt` doesn't install the runtime packages, so a new setup needs both files | AI service |

## Review and test evidence

- **Code review:** Person S reviewed #79 (approved) and #80 (findings became #81). #81 and #82 change Person Z's code and were merged before he reviewed them; his review is asked for on #9. Bug checks: backend (2026-11-27, twice), app (2026-11-27, twice), AI service (2026-11-29, live), Sprints 3 and 4 together (2026-11-27).
- **Tests on `main` (`2b20d87`, 2026-11-29):** app 318 unit tests, 36 UI tests and lint with no issues; backend 478 on SQLite and 478 on PostgreSQL 17; AI service 614, including the live tests on `qwen2.5:3b` and `nomic-embed-text`.
- **End-to-end runs (2026-11-29):**
  - Through the backend's API on `7f4c5fd`: upload, ask, chat citations, task extraction, DOCX, PNG with OCR, isolation between students, delete.
  - In the app on the emulator on `2b20d87`, against the real backend and AI service: register, upload, Ready, Ask with sources, "Not enough information", chat with sources, delete. No server errors in either log.
- **Accessibility:** a full TalkBack pass by hand is still open.

## Demo script

Run it on one laptop with the Android emulator. It takes about 15 minutes.

1. **Backend** (from `backend/`, see `backend/README.md` → "Setup"): `docker compose up -d`, `alembic upgrade head`, `uvicorn app.main:app --host 0.0.0.0 --port 8000`. Check <http://localhost:8000/api/v1/health>.
2. **AI service** (from `ai-service/`): Ollama running with `qwen2.5:3b` and `nomic-embed-text`, Tesseract OCR installed. Install `requirements.txt` and `requirements-dev.txt`, copy `.env.example` to `.env`, set `INTERNAL_API_KEY` to the backend's value, then `.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001`. Ask one question before the demo, because the models' first load can be slow.
3. **App:** build the debug app with `USE_BACKEND = true` (in `android/app/build.gradle.kts`, demo build only; don't commit the change) and install it on the emulator. Put `ai-service/tests/fixtures/sample_syllabus.pdf` in the emulator's Downloads.
4. Show, in this order:
   1. Sign in. Open the Documents tab and upload `sample_syllabus.pdf`. It shows "Processing", then "Ready".
   2. **Ask your documents:** "How much is the midterm exam worth?" The answer shows the file, the page and the excerpt it comes from.
   3. Ask something the syllabus doesn't say ("Who grades the lab reports?"): "Not enough information", no made-up answer.
   4. **Chat:** in the Assistant tab, "According to my syllabus, when is the programming project due?" The reply cites the syllabus.
   5. Try to upload a file that isn't allowed (a renamed file or one over 10 MB): the backend's reason is shown.
   6. Delete the document. Ask again: the assistant no longer uses it.
   7. Tests: `pytest tests/test_documents.py` in `backend/` and `pytest -m ollama` in `ai-service/`.

## Demo session (fill in)

| | |
|---|---|
| Date | 2026-11-29, online on Microsoft Teams (screen share), together with the Sprint 3 demo |
| Attendees | Person S, Person J, Person Z |
| AI service used | real: `main` at `2b20d87`, Ollama with `qwen2.5:3b` and `nomic-embed-text` |
| Shown | All 7 steps of the demo script, on the Android emulator against the real backend and AI service on Person S's laptop. |
| Feedback | None |
| New backlog items | None |

## Backlog changes

- Person Z's seven Sprint 4 items in #7: ticked on 2026-11-29.
- Sprint 4 Agile items: "Test the integrated increment" ticked on 2026-11-29; "Review acceptance criteria", "Record defects and feedback" and "Update the backlog based on results" ticked with this review.
- Carried to Sprint 5, under the #7 items they belong to:

| Item | Sprint 5 item in #7 |
|---|---|
| The AI items under "Known limits and feedback" (source order, the Turkish exam-date answer, the quote check in chat, `course` for document tasks, `requirements-dev.txt`) | Person Z: "Verify RAG grounding and citation correctness", "Fix critical AI failures", "Document initial AI evaluation and limitations" |
| Person Z's review of #81 and #82 | Agile: "Review final pull requests and tests" |
| The SQLite quick start in `backend/README.md`, and the backend running on Person Z's machine | Person J: "Verify setup instructions" |
| The TalkBack pass by hand | Person S: "Run UI and end-to-end tests" |
| Deciding `USE_BACKEND` for the demo build | Person S: "Prepare the user-facing demonstration" |
| Booking the Sprint 5 demo date | Agile: "Prepare Agile documentation and demonstration materials" |

- Not planned: task extraction from a document in the app (the backend and AI service support it; it isn't a Person S item in #7); web citations (left out of Sprint 4 by agreement).
