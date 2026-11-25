"""Shared fixtures.

Database tests run on in-memory SQLite by default. Set TEST_DATABASE_URL to run
them on another database, e.g. the PostgreSQL from compose.yaml:

    TEST_DATABASE_URL=postgresql+psycopg://smartstudent:smartstudent@localhost:5432/smartstudent_test

That database is emptied by the tests; never point it at real data.
"""

import os
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, StaticPool, text
from sqlalchemy.orm import Session

from app import models  # noqa: F401  (registers the tables)
from app.config import Settings
from app.database import Base, make_engine
from app.main import create_app

TEST_SECRET = "test-secret-key-that-is-at-least-32-characters-long"
TEST_INTERNAL_KEY = "test-internal-api-key-shared-with-the-ai-service"
TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")


@pytest.fixture
def settings() -> Settings:
    return Settings(
        ENVIRONMENT="test",
        DATABASE_URL="sqlite://",
        SECRET_KEY=TEST_SECRET,
        INTERNAL_API_KEY=TEST_INTERNAL_KEY,
        _env_file=None,  # type: ignore[call-arg]  # ignore a developer's backend/.env
    )


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def _drop_everything(engine: Engine) -> None:
    Base.metadata.drop_all(engine)
    with engine.begin() as connection:
        connection.execute(text("DROP TABLE IF EXISTS alembic_version"))


@pytest.fixture
def engine() -> Iterator[Engine]:
    """An empty database without tables."""
    if TEST_DATABASE_URL:
        db_engine = make_engine(TEST_DATABASE_URL)
    else:
        # One shared connection, so every session sees the same in-memory database.
        db_engine = make_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
    _drop_everything(db_engine)
    yield db_engine
    _drop_everything(db_engine)
    db_engine.dispose()


@pytest.fixture
def db(engine: Engine) -> Iterator[Session]:
    """A session on a database with all tables created from the models."""
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as session:
        yield session
