"""Application settings, read from environment variables and `backend/.env`.

Secrets have no defaults on purpose: the server refuses to start without them,
so a forgotten setting can never fall back to a value that is public on GitHub.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

API_V1_PREFIX = "/api/v1"

SECRET_KEY_MIN_LENGTH = 32
# A random key has many different characters; "x" * 32 or padding doesn't.
SECRET_KEY_MIN_DISTINCT = 10

# backend/.env, wherever the server or alembic is started from.
ENV_FILE = Path(__file__).resolve().parents[1] / ".env"

_ENV = SettingsConfigDict(env_file=ENV_FILE, env_file_encoding="utf-8", extra="ignore")


class DatabaseSettings(BaseSettings):
    """Only what migrations need, so `alembic` runs without the app's secrets."""

    model_config = _ENV

    database_url: str = Field(min_length=1)


class Settings(BaseSettings):
    model_config = _ENV

    project_name: str = "SmartStudent AI Backend"
    environment: Literal["development", "test", "production"] = "development"

    database_url: str = Field(min_length=1)
    secret_key: SecretStr

    # Agreed values from the API contract (v0.3/v0.4).
    access_token_expire_seconds: int = Field(default=86_400, gt=0)
    proposal_ttl_hours: int = Field(default=24, gt=0)
    max_upload_bytes: int = Field(default=10 * 1024 * 1024, gt=0)

    @field_validator("secret_key")
    @classmethod
    def _secret_key_is_strong(cls, value: SecretStr) -> SecretStr:
        raw = value.get_secret_value().strip()
        if len(raw) < SECRET_KEY_MIN_LENGTH or len(set(raw)) < SECRET_KEY_MIN_DISTINCT:
            raise ValueError(
                f"SECRET_KEY must be a random value of at least {SECRET_KEY_MIN_LENGTH}"
                " characters; see .env.example"
            )
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # values come from the environment


def get_database_url() -> str:
    return DatabaseSettings().database_url  # type: ignore[call-arg]
