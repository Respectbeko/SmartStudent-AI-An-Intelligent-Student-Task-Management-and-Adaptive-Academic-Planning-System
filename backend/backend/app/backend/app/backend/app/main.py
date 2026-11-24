from fastapi import FastAPI
from app.config import settings
from app.database import Base, engine

# Create tables on startup (for Sprint 1 development; use Alembic later)
Base.metadata.create_all(bind=engine)

app = FastAPI(
    title=settings.PROJECT_NAME,
    version="0.2.0",
    openapi_url=f"{settings.API_V1_PREFIX}/openapi.json"
)

@app.get(f"{settings.API_V1_PREFIX}/health", tags=["Health"])
def health_check():
    return {
        "status": "ok",
        "service": "backend",
        "version": "0.2.0"
    }
