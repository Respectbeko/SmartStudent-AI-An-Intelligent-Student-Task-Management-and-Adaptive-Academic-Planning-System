from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    PROJECT_NAME: str = "SmartStudent AI Backend"
    API_V1_PREFIX: str = "/api/v1"
    DATABASE_URL: str = "postgresql://postgres:password@localhost:5432/smartstudent_db"
    SECRET_KEY: str = "super-secret-dev-key"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440  # 24 hours
    AI_SERVICE_URL: str = "http://localhost:8001"

    # Upload limits (in bytes) for Q4 in API Contract v0.2
    MAX_PDF_SIZE: int = 20 * 1024 * 1024   # 20 MB
    MAX_DOCX_SIZE: int = 15 * 1024 * 1024  # 15 MB
    MAX_XLSX_SIZE: int = 10 * 1024 * 1024  # 10 MB
    MAX_IMAGE_SIZE: int = 5 * 1024 * 1024  # 5 MB (PNG/JPEG)

    class Config:
        env_file = ".env"

settings = Settings()
