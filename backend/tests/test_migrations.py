"""The Alembic migrations build exactly the schema the models describe."""

from pathlib import Path

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import Engine, inspect

from app.database import Base

BACKEND_DIR = Path(__file__).resolve().parents[1]


def _alembic_config(engine: Engine, connection: object) -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    config.attributes["connection"] = connection
    config.attributes["configure_logger"] = False
    return config


def test_upgrade_matches_the_models_and_downgrade_removes_everything(engine: Engine) -> None:
    with engine.begin() as connection:
        command.upgrade(_alembic_config(engine, connection), "head")

    assert set(inspect(engine).get_table_names()) == {
        "alembic_version", "students", "tasks", "proposed_tasks", "availabilities", "documents",
        "conversations", "chat_messages", "study_plans", "study_sessions", "study_plan_unscheduled",
        "jobs", "chat_citations", "task_extractions", "pending_document_deletions",
    }
    with engine.connect() as connection:
        diff = compare_metadata(
            MigrationContext.configure(connection, opts={"compare_type": True}), Base.metadata
        )
    assert diff == []

    with engine.begin() as connection:
        command.downgrade(_alembic_config(engine, connection), "base")

    assert set(inspect(engine).get_table_names()) == {"alembic_version"}


def test_there_is_one_migration_head() -> None:
    from alembic.script import ScriptDirectory

    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    assert len(ScriptDirectory.from_config(config).get_heads()) == 1


def test_the_sprint_3_migration_keeps_estimates_that_were_set_on_purpose(engine: Engine) -> None:
    import uuid
    from datetime import datetime, timezone

    import sqlalchemy as sa

    students = sa.table("students", sa.column("id", sa.Uuid), sa.column("email", sa.String),
                        sa.column("full_name", sa.String), sa.column("hashed_password", sa.String),
                        sa.column("created_at", sa.DateTime(timezone=True)),
                        sa.column("updated_at", sa.DateTime(timezone=True)))
    tasks = sa.table("tasks", sa.column("id", sa.Uuid), sa.column("student_id", sa.Uuid),
                     sa.column("title", sa.String), sa.column("due_date_only", sa.Boolean),
                     sa.column("priority", sa.String), sa.column("status", sa.String),
                     sa.column("category", sa.String), sa.column("estimated_minutes", sa.Integer),
                     sa.column("created_at", sa.DateTime(timezone=True)),
                     sa.column("updated_at", sa.DateTime(timezone=True)))
    now = datetime(2026, 11, 25, tzinfo=timezone.utc)
    student = uuid.uuid4()
    with engine.begin() as connection:
        command.upgrade(_alembic_config(engine, connection), "985bd80b4917")
        connection.execute(students.insert().values(id=student, email="a@b.c", full_name="Ada",
                                                    hashed_password="x", created_at=now, updated_at=now))
        for title, minutes in (("default", 60), ("set", 90), ("short", 10)):
            connection.execute(tasks.insert().values(
                id=uuid.uuid4(), student_id=student, title=title, due_date_only=False, priority="medium",
                status="todo", category="other", estimated_minutes=minutes, created_at=now, updated_at=now))
        command.upgrade(_alembic_config(engine, connection), "head")
        rows = dict(connection.execute(sa.select(tasks.c.title, tasks.c.estimated_minutes)).all())

    assert rows == {"default": None, "set": 90, "short": 15}
