# Backend Architecture, Data Access & Validation (Sprint 1)

## 1. Tech Stack & Conventions
- **Framework:** FastAPI (Python) with Pydantic v2 for strict validation.
- **Database:** PostgreSQL with SQLAlchemy ORM.
- **API Prefix:** `/api/v1/`
- **Formatting:** `snake_case` JSON keys, ISO-8601 UTC timestamps (`Z` offset), FastAPI's native `{"detail": "..."}` and `422` error format, and `503 Service Unavailable` when the AI service is unreachable.

## 2. Data Access & Student Isolation Rules
1. **Strict Tenant Isolation:** Every table (`tasks`, `proposed_tasks`, `availabilities`, `documents`, `conversations`, `chat_messages`, `study_plans`, `jobs`) enforces a non-null `student_id` foreign key; plan sessions belong to their plan.
2. **Authentication:** Android authenticates via JSON `POST /api/v1/auth/login` returning a 24-hour JWT `Bearer` token (`expires_in: 86400`).
3. **AI & MCP Isolation:** The AI service (`ai-service/`) never connects directly to PostgreSQL; it interacts strictly via internal HTTP endpoints (`/internal/v1/*`) and Streamable HTTP MCP tools (`/mcp`) scoped to `student_id`.
4. **Human-in-the-Loop Confirmation:** AI-extracted tasks are stored in `proposed_tasks` with a 24-hour TTL and promoted to `tasks` only upon explicit confirmation via `POST /api/v1/tasks/proposals/confirm`.
5. **Study plans (Sprint 3):** generated plans are `proposed` (24-hour TTL) and become the student's plan only via `POST /api/v1/study-plans/{id}/confirm`. The backend's scheduler (`app/planner.py`) places every session and enforces the rules; the AI only advises (order, minutes, rationale), and without it the backend plans alone.

## 3. Input Validation Rules
- **Deadlines & Time Zones:** Clients send `X-Timezone: <IANA id>` on every request. Date-only deadlines (`due_date_only: true` + `due_date: "YYYY-MM-DD"`) are normalized to `23:59:00` in the student's `X-Timezone` and stored in UTC in `due_at`.
- **Uploads:** Max 10 MB per file (`413` if exceeded), up to 100 pages for PDF/DOCX, and ~20 MP for PNG/JPEG.
