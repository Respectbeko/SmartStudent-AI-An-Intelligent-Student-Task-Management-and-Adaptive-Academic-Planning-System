"""Alembic environment. Run from `backend/`: `alembic upgrade head`.

The database URL comes from `DATABASE_URL` (via app.config), unless a caller
(e.g. the tests) sets `sqlalchemy.url` or passes a connection.
"""

from logging.config import fileConfig
from typing import Any

from alembic import context
from sqlalchemy import pool

from app import models  # noqa: F401  (registers the tables on Base.metadata)
from app.config import get_database_url
from app.database import Base, UTCDateTime, make_engine

config = context.config

if config.config_file_name is not None and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _url() -> str:
    url = config.get_main_option("sqlalchemy.url")
    if url:
        return url
    return get_database_url()


def _render_item(type_: str, obj: Any, autogen_context: Any) -> str | bool:
    # Migrations use the plain SQL type, so they don't depend on app code.
    if type_ == "type" and isinstance(obj, UTCDateTime):
        return "sa.DateTime(timezone=True)"
    return False


def _configure(**kwargs: Any) -> None:
    context.configure(
        target_metadata=target_metadata,
        compare_type=True,
        render_item=_render_item,
        # SQLite can't ALTER most things; batch mode copies the table instead.
        render_as_batch=True,
        **kwargs,
    )


def run_migrations_offline() -> None:
    _configure(url=_url(), literal_binds=True, dialect_opts={"paramstyle": "named"})
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connection = config.attributes.get("connection")
    if connection is not None:
        _configure(connection=connection)
        with context.begin_transaction():
            context.run_migrations()
        return

    engine = make_engine(_url(), poolclass=pool.NullPool)
    with engine.connect() as connection:
        _configure(connection=connection)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
