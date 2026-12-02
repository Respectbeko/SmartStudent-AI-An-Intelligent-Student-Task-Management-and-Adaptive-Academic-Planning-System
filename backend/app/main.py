"""FastAPI application.

Run locally (from `backend/`):  uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
The Android emulator then reaches it at http://10.0.2.2:8000/api/v1/.

The schema is managed by Alembic (`alembic upgrade head`), not created at
startup, so the app starts (and `health` answers) without touching the database.
"""

import asyncio
import logging
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from fastapi import APIRouter, FastAPI
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker
from starlette.concurrency import run_in_threadpool

from app.ai_client import AIClient
from app.clock import Clock, system_clock
from app.config import Settings, get_settings
from app.database import get_session_factory, make_engine
from app.documents import DocumentProcessor, retry_deletions
from app.errors import install_error_handlers
from app.routers import auth, availability, chat, documents, study_plans, tasks
from app.routers.mcp_server import create_mcp_app, create_mcp_server

VERSION = "0.4.0"

logger = logging.getLogger(__name__)


def create_app(
    settings: Settings | None = None, *, ai_client: AIClient | None = None, clock: Clock | None = None
) -> FastAPI:
    """`ai_client` replaces the real AI service client, `clock` the current time (tests)."""
    own_settings = settings is not None
    settings = settings or get_settings()
    prefix = settings.API_V1_PREFIX
    docs_enabled = settings.ENVIRONMENT != "production"

    # An app made with its own settings (tests) uses their DATABASE_URL, never
    # the one in backend/.env: otherwise a test could read or change the
    # developer's database (e.g. queue their documents again at startup).
    own_engine: list[Engine] = []
    own_sessions: list[sessionmaker[Session]] = []
    own_lock = threading.Lock()

    def configured_sessions() -> sessionmaker[Session]:
        if not own_settings:
            return get_session_factory()
        with own_lock:
            if not own_sessions:
                own_engine.append(make_engine(settings.DATABASE_URL))
                own_sessions.append(sessionmaker(bind=own_engine[0], autoflush=False, expire_on_commit=False))
            return own_sessions[0]

    def open_session() -> Session:
        # Looked up per call, so tests can set app.state.session_factory.
        factory = app.state.session_factory or configured_sessions()
        return factory()

    mcp_server = create_mcp_server(open_session, settings)
    mcp_app = create_mcp_app(mcp_server, settings)

    async def retry_document_deletions() -> None:
        # Deleted documents whose chunks the AI service hasn't deleted yet.
        while True:
            await asyncio.sleep(settings.DOCUMENT_DELETE_RETRY_SECONDS)
            try:
                await run_in_threadpool(
                    retry_deletions, open_session, app.state.ai_client, app.state.clock
                )
            except Exception:
                logger.exception("retrying document deletions failed")

    def resume_documents() -> None:
        # Documents that were waiting for their turn when the backend stopped.
        try:
            resumed = app.state.documents.resume()
        except Exception:
            logger.exception("queueing the waiting documents again failed")
            return
        if resumed:
            logger.info("queued %d waiting documents again", resumed)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        await run_in_threadpool(resume_documents)
        retries = asyncio.create_task(retry_document_deletions())
        try:
            # The MCP transport needs its task group running while the app serves.
            async with mcp_server.session_manager.run():
                yield
        finally:
            retries.cancel()
            with suppress(asyncio.CancelledError):
                await retries
            for engine in own_engine:
                engine.dispose()

    app = FastAPI(
        lifespan=lifespan,
        title=settings.PROJECT_NAME,
        version=VERSION,
        openapi_url=f"{prefix}/openapi.json" if docs_enabled else None,
        docs_url=f"{prefix}/docs" if docs_enabled else None,
        redoc_url=None,
    )
    app.state.settings = settings
    app.state.ai_client = ai_client or AIClient.from_settings(settings)
    app.state.session_factory = None  # None: the configured database
    # Sessions outside a request: the MCP tools and background jobs.
    app.state.open_session = open_session
    app.state.clock = clock or system_clock
    # Uploaded documents, one at a time, in a background thread.
    app.state.documents = DocumentProcessor(
        open_session, lambda: app.state.ai_client, settings, lambda: app.state.clock
    )
    install_error_handlers(app)

    api = APIRouter(prefix=prefix)

    @api.get("/health", tags=["health"])
    def health() -> dict[str, str]:
        """Liveness check. No auth, no database."""
        return {"status": "ok"}

    api.include_router(auth.router)
    api.include_router(auth.users_router)
    api.include_router(tasks.router)
    api.include_router(chat.router)
    api.include_router(availability.router)
    api.include_router(study_plans.router)
    api.include_router(study_plans.jobs_router)
    api.include_router(documents.router)
    api.include_router(documents.assistant_router)
    app.include_router(api)
    # Backend ⇄ AI service only (internal key), not part of the app's API.
    app.mount("/internal/v1", mcp_app)
    return app


def __getattr__(name: str) -> FastAPI:
    # `uvicorn app.main:app` builds the app on first access, so importing this
    # module (e.g. in tests) doesn't require the environment to be configured.
    if name == "app":
        application = create_app()
        globals()["app"] = application
        return application
    raise AttributeError(name)
