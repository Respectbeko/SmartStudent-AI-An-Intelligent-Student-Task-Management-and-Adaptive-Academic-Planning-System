"""Shared fixtures.

Database tests run on in-memory SQLite by default. Set TEST_DATABASE_URL to run
them on another database, e.g. the PostgreSQL from compose.yaml:

    TEST_DATABASE_URL=postgresql+psycopg://smartstudent:smartstudent@127.0.0.1:5432/smartstudent_test

That database is emptied by the tests; never point it at real data.
"""

import json
import os
from collections.abc import Callable, Iterator
from datetime import datetime, timezone
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, StaticPool, text
from sqlalchemy.orm import Session, sessionmaker

from app import models  # noqa: F401  (registers the tables)
from app.ai_client import AIClient
from app.config import Settings
from app.database import Base, get_db, make_engine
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


# --- API tests: the app on the test database, with a fake AI service ---------


class FakeAIService:
    """Stands in for the AI service at the HTTP level, so the real AIClient
    (request body, headers, error mapping, parsing) is what gets tested.

    Set `answer` to the JSON to return, or `status`/`raw`/`error` to fail.
    """

    def __init__(self) -> None:
        self.answer: Any = {"proposals": [], "warnings": []}
        self.status = 200
        self.raw: bytes | None = None
        self.error: Exception | None = None
        self.requests: list[httpx2.Request] = []
        # Runs at the moment a request arrives (e.g. to inspect the database).
        self.on_request: Callable[[], None] | None = None
        # Answers by (method, path), e.g. ("DELETE", "/internal/v1/documents/…")
        # or a path prefix ending in "/"; a None body sends no content.
        self.routes: dict[tuple[str, str], tuple[int, Any]] = {}

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        if self.on_request is not None:
            self.on_request()
        if self.error is not None:
            raise self.error
        for (method, path), (status, body) in self.routes.items():
            if request.method == method and (
                request.url.path == path or (path.endswith("/") and request.url.path.startswith(path))
            ):
                if body is None:
                    return httpx2.Response(status)
                return httpx2.Response(status, json=body)
        if self.raw is not None:
            return httpx2.Response(self.status, content=self.raw)
        return httpx2.Response(self.status, json=self.answer)

    @property
    def last_body(self) -> Any:
        return json.loads(self.requests[-1].content)


AI_TEST_URL = "http://ai.test"
FIXED_NOW = datetime(2026, 11, 25, 9, 30, tzinfo=timezone.utc)


@pytest.fixture
def fake_ai() -> FakeAIService:
    return FakeAIService()


@pytest.fixture
def api(settings: Settings, engine: Engine, fake_ai: FakeAIService) -> Iterator[TestClient]:
    """A client for the full API on an empty database with all tables."""
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def test_db() -> Iterator[Session]:
        session = factory()
        try:
            yield session
        finally:
            session.close()

    ai_client = AIClient(
        AI_TEST_URL,
        TEST_INTERNAL_KEY,
        timeout=5,
        transport=httpx2.MockTransport(fake_ai.handle),
        clock=lambda: FIXED_NOW,
    )
    app = create_app(settings, ai_client=ai_client)
    app.dependency_overrides[get_db] = test_db
    app.state.session_factory = factory  # the MCP tools' database
    with TestClient(app) as test_client:
        yield test_client


PASSWORD = "correct horse battery"


def register(api: TestClient, email: str = "ada@uni.edu", name: str = "Ada Lovelace") -> None:
    response = api.post(
        "/api/v1/auth/register", json={"email": email, "password": PASSWORD, "full_name": name}
    )
    assert response.status_code == 201, response.text


def sign_in(api: TestClient, email: str = "ada@uni.edu") -> dict[str, str]:
    """Registers `email` and returns the headers the app sends on every request."""
    register(api, email)
    response = api.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert response.status_code == 200, response.text
    return {
        "Authorization": f"Bearer {response.json()['access_token']}",
        "X-Timezone": "Europe/Istanbul",
    }


@pytest.fixture
def ada(api: TestClient) -> dict[str, str]:
    return sign_in(api, "ada@uni.edu")


@pytest.fixture
def bob(api: TestClient) -> dict[str, str]:
    return sign_in(api, "bob@uni.edu")
