from datetime import datetime, timedelta, timezone, time, date
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from typing import Optional
from uuid import UUID
from fastapi import Depends, HTTPException, Header, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import JWTError, jwt
from passlib.context import CryptContext
from sqlalchemy.orm import Session
from app.config import settings
from app.database import get_db
from app.models import Student

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
# auto_error=False ensures missing Bearer headers return 401 (not 403) per Android contract
bearer_scheme = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)


def create_access_token(student_id: UUID) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    payload = {"sub": str(student_id), "exp": expire}
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def get_current_student(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> Student:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Not authenticated or token expired",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise credentials_exception

    try:
        payload = jwt.decode(
            credentials.credentials,
            settings.SECRET_KEY,
            algorithms=[settings.ALGORITHM],
        )
        student_id_str: Optional[str] = payload.get("sub")
        if not student_id_str:
            raise credentials_exception
        student_uuid = UUID(student_id_str)
    except (JWTError, ValueError):
        raise credentials_exception

    student = db.query(Student).filter(Student.id == student_uuid).first()
    if not student:
        raise credentials_exception
    return student


def get_request_timezone(
    x_timezone: Optional[str] = Header(default="UTC", alias="X-Timezone")
) -> ZoneInfo:
    try:
        return ZoneInfo(x_timezone or "UTC")
    except ZoneInfoNotFoundError:
        return ZoneInfo("UTC")


def normalize_date_only_deadline(
    tz: ZoneInfo,
    due_date_str: Optional[str] = None,
    due_at_dt: Optional[datetime] = None,
) -> tuple[datetime, str]:
    """
    Normalizes a date-only deadline to 23:59:00 in the student's X-Timezone, then converts to UTC.
    Returns (due_at_utc, "YYYY-MM-DD").
    """
    if due_date_str:
        target_date: date = datetime.strptime(due_date_str, "%Y-%m-%d").date()
    elif due_at_dt:
        target_date = due_at_dt.astimezone(tz).date()
    else:
        raise ValueError("Either due_date or due_at must be provided when due_date_only is true")

    local_end_of_day = datetime.combine(target_date, time(23, 59, 0), tzinfo=tz)
    return local_end_of_day.astimezone(timezone.utc), target_date.isoformat()
