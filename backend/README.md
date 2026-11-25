# SmartStudent AI backend

FastAPI + Pydantic + SQLAlchemy + PostgreSQL. It serves the REST API that the Android app uses, as described in [`docs/api-contract.md`](../docs/api-contract.md) (Draft v0.4).

**Sprint 1 (this code) is the foundation only:** settings, database, models, schemas, migrations, the deadline and time zone rules, and `GET /api/v1/health`. Auth, tasks, proposals, chat and MCP come in later sprints and build on it.

## Setup

Python 3.11 or later. Run everything from `backend/`.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt

cp .env.example .env          # then set SECRET_KEY and INTERNAL_API_KEY (the file explains how)
docker compose up -d          # local PostgreSQL on 127.0.0.1:5432
alembic upgrade head          # create the tables
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

- Health check: <http://localhost:8000/api/v1/health> → `{"status": "ok"}`
- API docs (not in production): <http://localhost:8000/api/v1/docs>
- From the Android emulator: `http://10.0.2.2:8000/api/v1/`. `--host 0.0.0.0` is needed for that.

The server refuses to start without `DATABASE_URL`, `SECRET_KEY` and `INTERNAL_API_KEY`; each secret must be at least 32 random characters. There are no default secrets in the code, so a missing setting can't fall back to a value that is public on GitHub.

In code, use `from app.config import settings` (`settings.SECRET_KEY`, `settings.ACCESS_TOKEN_EXPIRE_MINUTES`, …) and `from app.database import get_db, SessionLocal, engine`. All of them are created on first use, not at import, so tests can import any module without a `.env`.

## Tests

```bash
pytest
```

By default the database tests use in-memory SQLite, so no PostgreSQL is needed. To run them on PostgreSQL, point `TEST_DATABASE_URL` at an empty database that the tests may wipe:

```bash
docker compose exec db createdb -U smartstudent smartstudent_test
TEST_DATABASE_URL=postgresql+psycopg://smartstudent:smartstudent@localhost:5432/smartstudent_test pytest
```

## Layout

```
backend/
  app/
    main.py        create_app(): the FastAPI app, routers under /api/v1
    config.py      Settings from the environment / .env
    errors.py      422 bodies with messages for students
    database.py    engine, sessions (get_db), Base, UTCDateTime
    models.py      Student, Task, ProposedTask, Availability, Document and the enums
    schemas/       request and response bodies (user, task, proposal, chat)
    deadlines.py   date-only deadlines and PATCH rules (pure functions)
    timezones.py   X-Timezone header → ZoneInfo (RequestZone dependency)
  migrations/      Alembic; one file per schema change
  tests/
```

## Rules from the contract that the code enforces

- **Enums** are lower-case, exactly as in the contract: status `todo | in_progress | done`, priority `low | medium | high`, category `assignment | exam | project | quiz | presentation | other`. They're stored as text with a CHECK constraint, not as PostgreSQL ENUM types, so adding a value is a simple migration.
- **Timestamps** are always time-zone-aware UTC and are serialized with `Z`. A naive `datetime` is refused when it's saved, and a request timestamp without an offset is a `422`.
- **Deadlines** (contract section "Deadlines"): a deadline has a date and time, a date only, or none. For a date-only deadline, `due_date` is the source of truth, and `due_at` is 23:59 that day in the request's `X-Timezone` (never the server's zone). The database rejects any other combination (`ck_*_deadline_shape`). `app/deadlines.py` has the create and PATCH rules. A PATCH that sends a new `due_at` for a date-only task uses it; it never silently keeps the stored day.
- **PATCH**: only the fields that are sent change, and `null` clears `description`, `course`, `due_at` and `due_date` (`TaskUpdate.changes()`). `null` for any other field is a `422`.
- **X-Timezone**: a missing or unknown zone falls back to UTC.
- **Emails** are stored lower-cased and are unique. Passwords are 8–128 characters and are never trimmed. Names are 2–100 characters.
- **Students only see their own data**: every table has a `student_id`, and deleting a student deletes their rows. The API calls the account "User" (`users/me`), but the internal names (`Student`, `student_id`) never appear in the JSON.
- **Proposals** (`proposed_tasks`) record `expires_at`, plus `confirmed_at` once they're confirmed, so each one can be confirmed only once. `proposal.is_confirmed` works in Python and in queries.
- **Tasks** have `estimated_minutes` (5–1440, default 60) for the study planner. It's an extra JSON field that isn't in the contract yet; the app ignores it.
- **Availability** (`availabilities`): weekly slots, `day_of_week` 0 (Monday) to 6, with `"HH:MM"` start and end times in UTC. The database checks the ranges.
- **Documents** (`documents`): `content_type` is the MIME type, `status` is `processing | ready | failed` (contract values), and there are `page_count` and `error_message`. `file_path` stays server-side.
- **Errors**: `422` keeps FastAPI's `{"detail": [{"loc", "msg", "type"}]}` shape, because the app joins the `msg` values and shows them. `app/errors.py` writes each `msg` for a student (for example "Password must have at least 8 characters.") and leaves out `input`, so a rejected password is never echoed back. Write `HTTPException` details for students too.
- **Sign-in** accepts any password up to 1024 characters, so a wrong one always gets `401` ("Wrong email or password" in the app), never a `422`.
- **Chat** (`schemas/chat.py`, endpoint in a later sprint): `message` is at most 2000 characters after trimming (`422` above that). `conversation_id` isn't parsed as a UUID, so an unknown one gets the agreed `404`. `client_message_id` marks retries of the same message. An assistant reply may have empty `content` only when it proposes tasks; otherwise it gets a fallback text, because the app treats an empty reply as an error.
- **`tasks/extract`** uses the contract names: `{"text"}` or `{"document_id"}` → `{"proposed_tasks", "warnings"}`.

## Schema changes

Change `app/models.py`, then:

```bash
alembic revision --autogenerate -m "short description"
```

Read the generated file before committing it. Autogenerate on SQLite writes boolean defaults as `sa.text('0')`, which PostgreSQL rejects; use `sa.false()` instead. `tests/test_migrations.py` fails if the migrations and the models drift apart.
