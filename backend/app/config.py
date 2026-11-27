"""Application settings, read from environment variables and `backend/.env`.

Use `from app.config import settings` (or `get_settings()`). Field names are
upper case, matching the environment variables.

Secrets have no defaults on purpose: the server refuses to start without them,
so a forgotten setting can never fall back to a value that is public on GitHub.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

SECRET_MIN_LENGTH = 32
# A random key has many different characters; "x" * 32 or padding doesn't.
SECRET_MIN_DISTINCT = 10

# backend/.env, wherever the server or alembic is started from.
ENV_FILE = Path(__file__).resolve().parents[1] / ".env"

_ENV = SettingsConfigDict(env_file=ENV_FILE, env_file_encoding="utf-8", extra="ignore")


class DatabaseSettings(BaseSettings):
    """Only what migrations need, so `alembic` runs without the app's secrets."""

    model_config = _ENV

    DATABASE_URL: str = Field(min_length=1)


class Settings(BaseSettings):
    model_config = _ENV

    PROJECT_NAME: str = "SmartStudent AI Backend"
    ENVIRONMENT: Literal["development", "test", "production"] = "development"
    API_V1_PREFIX: str = "/api/v1"

    DATABASE_URL: str = Field(min_length=1)

    # Secrets: required, never logged (repr=False).
    SECRET_KEY: str = Field(repr=False)  # signs access tokens
    INTERNAL_API_KEY: str = Field(repr=False)  # AI service → backend (MCP, /internal)

    ALGORITHM: str = "HS256"
    # Agreed in v0.4: 24 h tokens (`expires_in: 86400` in the login response).
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=1440, gt=0)
    # 127.0.0.1, not localhost: on Windows localhost tries IPv6 first, which
    # added about 2 s to every AI call when the service listens on IPv4 only.
    AI_SERVICE_URL: str = "http://127.0.0.1:8001"
    # How long the backend waits for the AI service. Below the app's 90 s, so
    # the student gets the backend's 503 instead of a client timeout.
    AI_TIMEOUT_SECONDS: float = Field(default=75, gt=0, le=85)
    # AI calls running at once. Each one holds a worker thread for up to
    # AI_TIMEOUT_SECONDS; more get an immediate 503, so a hanging AI service
    # can't block sign-in and tasks for everyone.
    AI_MAX_CONCURRENT_CALLS: int = Field(default=8, ge=1, le=32)
    # Agreed limits: 10 MB per uploaded file, proposals expire after 24 h.
    MAX_FILE_SIZE_BYTES: int = Field(default=10 * 1024 * 1024, gt=0)
    PROPOSAL_TTL_HOURS: int = Field(default=24, gt=0)
    # Chat (contract v0.4): a conversation expires after this many days without
    # a message (then 404), and the AI sees this many earlier messages.
    CHAT_CONVERSATION_TTL_DAYS: int = Field(default=7, gt=0)
    CHAT_HISTORY_MESSAGES: int = Field(default=10, ge=0, le=50)
    # Study plans (contract v0.5): the backend waits this long for the AI's
    # advice, then plans without it. The plan runs in a job, so the app's 90 s
    # limit doesn't apply.
    AI_PLAN_ADVICE_TIMEOUT_SECONDS: float = Field(default=60, gt=0, le=240)
    # Jobs (contract v0.4): finished jobs are kept this long, then 404. A job
    # still queued or running after JOB_STALE_MINUTES (e.g. the server was
    # restarted while it ran) is reported as failed.
    JOB_TTL_HOURS: int = Field(default=24, gt=0)
    JOB_STALE_MINUTES: int = Field(default=10, gt=0)

    # Documents (contract "Backend decisions (Sprint 4)"). Uploaded files are
    # stored here, named by the document id; keep it outside the repository.
    UPLOAD_DIR: Path = Path.home() / ".smartstudent" / "uploads"
    MAX_DOCUMENTS_PER_STUDENT: int = Field(default=50, ge=1)
    MAX_DOCUMENT_PAGES: int = Field(default=100, ge=1)
    # "About 20 megapixels": 20 MiB pixels, so a 20.2 MP phone photo still fits.
    MAX_IMAGE_PIXELS: int = Field(default=20 * 1024 * 1024, ge=1)
    # DOCX and XLSX are ZIP files; more than this unpacked is refused (zip bombs).
    MAX_UNPACKED_BYTES: int = Field(default=100 * 1024 * 1024, ge=1)
    # How long the backend waits for the AI service to process one document,
    # and when a document still `processing` is reported as failed (counted
    # from when its processing started).
    AI_DOCUMENT_TIMEOUT_SECONDS: float = Field(default=600, gt=0)
    DOCUMENT_STALE_MINUTES: int = Field(default=15, gt=0)
    # A document still waiting for its turn is reported as failed only after
    # this long (a safety net: waiting documents are queued again at startup).
    DOCUMENT_QUEUE_STALE_HOURS: int = Field(default=24, gt=0)
    # A document extraction job waits this long for the AI (contract decision 9).
    AI_DOCUMENT_EXTRACT_TIMEOUT_SECONDS: float = Field(default=600, gt=0)
    # Seconds between retries of the AI service's chunk deletion for deleted documents.
    DOCUMENT_DELETE_RETRY_SECONDS: float = Field(default=60, gt=0)

    @field_validator("SECRET_KEY", "INTERNAL_API_KEY")
    @classmethod
    def _secret_is_strong(cls, value: str) -> str:
        raw = value.strip()
        if len(raw) < SECRET_MIN_LENGTH or len(set(raw)) < SECRET_MIN_DISTINCT:
            raise ValueError(
                f"must be a random value of at least {SECRET_MIN_LENGTH} characters;"
                " see .env.example"
            )
        return raw

    @property
    def ACCESS_TOKEN_EXPIRE_SECONDS(self) -> int:  # noqa: N802  (matches the other names)
        return self.ACCESS_TOKEN_EXPIRE_MINUTES * 60


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # values come from the environment


def get_database_url() -> str:
    return DatabaseSettings().DATABASE_URL  # type: ignore[call-arg]


def __getattr__(name: str) -> Settings:
    # `from app.config import settings` reads the environment on first use,
    # not at import, so modules and tests can be imported without a .env.
    if name == "settings":
        return get_settings()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
