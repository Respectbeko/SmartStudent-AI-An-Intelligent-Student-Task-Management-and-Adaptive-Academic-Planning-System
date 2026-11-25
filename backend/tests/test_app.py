import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import Settings
from app.main import create_app
from tests.conftest import TEST_SECRET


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
    production = settings.model_copy(update={"environment": "production"})
    with TestClient(create_app(production)) as client:
        assert client.get("/api/v1/openapi.json").status_code == 404
        assert client.get("/api/v1/docs").status_code == 404
        assert client.get("/api/v1/health").status_code == 200


def _settings(**values: object) -> Settings:
    return Settings(_env_file=None, **values)  # type: ignore[arg-type]


def test_settings_require_a_database_url_and_a_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("SECRET_KEY", raising=False)

    with pytest.raises(ValidationError) as error:
        _settings()

    missing = {item["loc"][0] for item in error.value.errors()}
    assert missing == {"database_url", "secret_key"}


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
def test_settings_reject_weak_secrets(secret: str) -> None:
    with pytest.raises(ValidationError):
        _settings(database_url="sqlite://", secret_key=secret)


def test_settings_read_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "sqlite://")
    monkeypatch.setenv("SECRET_KEY", TEST_SECRET)

    settings = _settings()

    assert settings.database_url == "sqlite://"
    assert settings.secret_key.get_secret_value() == TEST_SECRET
    # The secret never shows up in logs or reprs.
    assert TEST_SECRET not in repr(settings)
    assert settings.access_token_expire_seconds == 86_400
    assert settings.max_upload_bytes == 10 * 1024 * 1024
