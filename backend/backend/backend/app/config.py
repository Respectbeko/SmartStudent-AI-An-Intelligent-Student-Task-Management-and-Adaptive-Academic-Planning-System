from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    PROJECT_NAME: str = "SmartStudent AI Backend"
    API_V1_PREFIX: str = "/api/v1"
    DATABASE_URL: str = "postgresql://postgres:password@localhost:5432/smartstudent_db"
    SECRET_KEY: str = "super-secret-dev-key-change-me"
    INTERNAL_API_KEY: str = "shared-internal-secret-with-ai-service"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440  # 24 hours (86400s)
    AI_SERVICE_URL: str = "http://localhost:8001"

    MAX_FILE_SIZE: int = 10 * 1024 * 1024  # 10 MB per file (v0.2 decision)

    class Config:
        env_file = ".env"

settings = Settings()
