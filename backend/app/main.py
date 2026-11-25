"""FastAPI application.

Run locally (from `backend/`):  uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
The Android emulator then reaches it at http://10.0.2.2:8000/api/v1/.

The schema is managed by Alembic (`alembic upgrade head`), not created at
startup, so the app starts (and `health` answers) without touching the database.
"""

from fastapi import APIRouter, FastAPI

from app.ai_client import AIClient
from app.config import Settings, get_settings
from app.errors import install_error_handlers
from app.routers import auth, tasks

VERSION = "0.2.0"


def create_app(settings: Settings | None = None, *, ai_client: AIClient | None = None) -> FastAPI:
    """`ai_client` replaces the real AI service client (tests)."""
    settings = settings or get_settings()
    prefix = settings.API_V1_PREFIX
    docs_enabled = settings.ENVIRONMENT != "production"

    app = FastAPI(
        title=settings.PROJECT_NAME,
        version=VERSION,
        openapi_url=f"{prefix}/openapi.json" if docs_enabled else None,
        docs_url=f"{prefix}/docs" if docs_enabled else None,
        redoc_url=None,
    )
    app.state.settings = settings
    app.state.ai_client = ai_client or AIClient.from_settings(settings)
    install_error_handlers(app)

    api = APIRouter(prefix=prefix)

    @api.get("/health", tags=["health"])
    def health() -> dict[str, str]:
        """Liveness check. No auth, no database."""
        return {"status": "ok"}

    api.include_router(auth.router)
    api.include_router(auth.users_router)
    api.include_router(tasks.router)
    app.include_router(api)
    return app


def __getattr__(name: str) -> FastAPI:
    # `uvicorn app.main:app` builds the app on first access, so importing this
    # module (e.g. in tests) doesn't require the environment to be configured.
    if name == "app":
        application = create_app()
        globals()["app"] = application
        return application
    raise AttributeError(name)
