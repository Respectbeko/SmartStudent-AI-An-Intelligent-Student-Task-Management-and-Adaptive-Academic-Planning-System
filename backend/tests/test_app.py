import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import Settings
from app.main import create_app
from tests.conftest import TEST_INTERNAL_KEY, TEST_SECRET


def test_health_answers_ok_without_a_database(client: TestClient) -> None:
    # The test settings point at an empty in-memory database without tables.
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_unknown_route_uses_the_fastapi_error_format(client: TestClient) -> None:
    response = client.get("/api/v1/nope")

    assert response.status_code == 404
    assert response.json() == {"detail": "Not Found"}


def test_docs_are_served_outside_production(client: TestClient) -> None:
    assert client.get("/api/v1/openapi.json").status_code == 200


def test_docs_are_hidden_in_production(settings: Settings) -> None:
    production = settings.model_copy(update={"ENVIRONMENT": "production"})
    with TestClient(create_app(production)) as client:
        assert client.get("/api/v1/openapi.json").status_code == 404
        assert client.get("/api/v1/docs").status_code == 404
        assert client.get("/api/v1/health").status_code == 200


def _settings(**values: object) -> Settings:
    return Settings(_env_file=None, **values)  # type: ignore[arg-type]


def test_settings_require_a_database_url_and_both_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("DATABASE_URL", "SECRET_KEY", "INTERNAL_API_KEY"):
        monkeypatch.delenv(name, raising=False)

    with pytest.raises(ValidationError) as error:
        _settings()

    missing = {item["loc"][0] for item in error.value.errors()}
    assert missing == {"DATABASE_URL", "SECRET_KEY", "INTERNAL_API_KEY"}


@pytest.mark.parametrize(
    "secret",
    [
        "short",
        "x" * 31,
        " " * 40,  # blank
        "x" * 64,  # long but not random
        "abcdefghij" * 3 + " " * 10,  # padding doesn't count
    ],
)
@pytest.mark.parametrize("field", ["SECRET_KEY", "INTERNAL_API_KEY"])
def test_settings_reject_weak_secrets(field: str, secret: str) -> None:
    values = {"DATABASE_URL": "sqlite://", "SECRET_KEY": TEST_SECRET, "INTERNAL_API_KEY": TEST_INTERNAL_KEY}
    values[field] = secret

    with pytest.raises(ValidationError):
        _settings(**values)


def test_settings_read_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "sqlite://")
    monkeypatch.setenv("SECRET_KEY", TEST_SECRET)
    monkeypatch.setenv("INTERNAL_API_KEY", TEST_INTERNAL_KEY)

    settings = _settings()

    assert settings.DATABASE_URL == "sqlite://"
    # Plain strings, so JWT libraries can use them directly.
    assert settings.SECRET_KEY == TEST_SECRET
    assert settings.INTERNAL_API_KEY == TEST_INTERNAL_KEY
    # Secrets never show up in logs or reprs.
    assert TEST_SECRET not in repr(settings) and TEST_INTERNAL_KEY not in repr(settings)
    assert settings.API_V1_PREFIX == "/api/v1"
    assert settings.ALGORITHM == "HS256"
    assert settings.ACCESS_TOKEN_EXPIRE_SECONDS == 86_400  # contract: expires_in 86400
    assert settings.MAX_FILE_SIZE_BYTES == 10 * 1024 * 1024
    assert settings.PROPOSAL_TTL_HOURS == 24


def test_settings_can_be_imported_by_name_lazily(monkeypatch: pytest.MonkeyPatch) -> None:
    # The backend's routers use `from app.config import settings`.
    import app.config as config

    monkeypatch.setenv("DATABASE_URL", "sqlite://")
    monkeypatch.setenv("SECRET_KEY", TEST_SECRET)
    monkeypatch.setenv("INTERNAL_API_KEY", TEST_INTERNAL_KEY)
    config.get_settings.cache_clear()
    try:
        from app.config import settings

        assert settings.SECRET_KEY == TEST_SECRET
        assert settings is config.get_settings()
    finally:
        config.get_settings.cache_clear()


def test_engine_and_session_local_can_be_imported_by_name(monkeypatch: pytest.MonkeyPatch) -> None:
    # The MCP server uses `SessionLocal()`, and the app's startup uses `engine`.
    import app.config as config
    import app.database as database

    monkeypatch.setenv("DATABASE_URL", "sqlite://")
    monkeypatch.setenv("SECRET_KEY", TEST_SECRET)
    monkeypatch.setenv("INTERNAL_API_KEY", TEST_INTERNAL_KEY)
    caches = (config.get_settings, database.get_engine, database.get_session_factory)
    for cache in caches:
        cache.cache_clear()
    try:
        from app.database import SessionLocal, engine

        assert engine is database.get_engine()
        with SessionLocal() as session:
            assert session.bind is engine
    finally:
        database.get_engine().dispose()
        for cache in caches:
            cache.cache_clear()
