from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from app.config import settings
from app.database import Base, engine
from app.routers import auth, tasks, availability, jobs, study_plans
from app.mcp_server import mcp


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(
    title=settings.PROJECT_NAME,
    version="0.4.0",
    openapi_url=f"{settings.API_V1_PREFIX}/openapi.json",
    lifespan=lifespan,
)


@app.middleware("http")
async def verify_mcp_internal_key(request: Request, call_next):
    if request.url.path.startswith("/mcp"):
        api_key = request.headers.get("X-Internal-API-Key")
        if api_key != settings.INTERNAL_API_KEY:
            return JSONResponse(
                status_code=status.HTTP_401_UNAUTHORIZED,
                content={"detail": "Invalid or missing X-Internal-API-Key"},
            )
    return await call_next(request)


@app.get(f"{settings.API_V1_PREFIX}/health", tags=["Health"])
def health_check():
    return {
        "status": "ok",
        "service": "backend",
        "version": "0.4.0",
    }


app.include_router(auth.router, prefix=settings.API_V1_PREFIX)
app.include_router(auth.users_router, prefix=settings.API_V1_PREFIX)
app.include_router(tasks.router, prefix=settings.API_V1_PREFIX)
app.include_router(availability.router, prefix=settings.API_V1_PREFIX)
app.include_router(jobs.router, prefix=settings.API_V1_PREFIX)
app.include_router(study_plans.router, prefix=settings.API_V1_PREFIX)

# Mount Streamable HTTP MCP server at /mcp
app.mount("/mcp", mcp.streamable_http_app())
