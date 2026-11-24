# Backend Architecture, Data Access & Validation (Sprint 1)

## 1. Tech Stack & Conventions
- **Framework:** FastAPI (Python) with Pydantic v2 for strict request/response validation.
- **Database:** PostgreSQL with SQLAlchemy ORM.
- **API Prefix:** `/api/v1/`
- **Formatting:** `snake_case` JSON keys, ISO-8601 UTC timestamps, standard FastAPI `422` validation errors, and `503 Service Unavailable` when the AI service is unreachable.

## 2. Data Access & Student Isolation Rules
1. **Strict Tenant Isolation:** Every database table (`tasks`, `proposed_tasks`, `availabilities`, `documents`) enforces a non-null `student_id` foreign key.
2. **Authentication:** Android clients authenticate via JWT `Bearer` tokens. All queries inject `current_student.id` from the verified token.
3. **AI & MCP Isolation:** The AI service (`ai-service/`) never connects directly to PostgreSQL. It accesses data strictly through authenticated internal APIs or approved MCP tools scoped to the requesting `student_id`.
4. **Human-in-the-Loop Confirmation:** AI-generated tasks are written to `proposed_tasks` first. They are promoted to the `tasks` table only when the student calls `POST /api/v1/tasks/proposals/confirm`.

## 3. Input Validation Rules
- **Timestamps:** All deadlines and schedule slots must include timezone offsets (UTC ISO-8601).
- **Uploads:** Allowed formats are `PDF`, `DOCX`, `XLSX`, `PNG`, and `JPEG`, validated by both file extension and MIME type before saving metadata.

## 4. Answers to Open API Contract Questions (Person J)
- **Q3 (Timeouts / Async):** Local Ollama inference (Qwen 2.5 3B) for study plans and RAG can exceed 30–60s depending on context length. We recommend supporting `202 Accepted` + polling for heavy plan generation if response time > 30s, while keeping simple task extraction synchronous (< 90s timeout).
- **Q4 (Upload Limits):** PDF: 20 MB, DOCX: 15 MB, XLSX: 10 MB, PNG/JPEG: 5 MB.
- **Q7 (Proposed Tasks Storage):** Yes, stored in `proposed_tasks` in PostgreSQL with a `24-hour` TTL (`expires_at`), allowing students to confirm proposals across app restarts without cluttering their active task list.
