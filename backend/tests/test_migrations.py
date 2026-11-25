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
        "conversations", "chat_messages",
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
