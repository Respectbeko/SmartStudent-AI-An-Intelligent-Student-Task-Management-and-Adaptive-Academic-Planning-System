"""Passwords, access tokens and the signed-in student.

Names follow the backend's existing code (`hash_password`, `verify_password`,
`create_access_token`, `get_current_student`, `get_request_timezone`).

- Passwords are hashed with Argon2 (argon2-cffi). Unlike bcrypt it has no
  72-byte limit, so every password of up to 128 characters counts in full.
- Access tokens are HS256 JWTs (PyJWT) with the student's id as `sub`, valid
  for ACCESS_TOKEN_EXPIRE_MINUTES (24 h, `expires_in: 86400`). There are no
  refresh tokens: a missing, expired or invalid token is a `401`, and the app
  sends the student back to sign in (contract, Conventions → Auth).
"""

import uuid
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Annotated

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import Settings, get_settings
from app.database import DbSession
from app.models import Student
from app.timezones import get_request_zone

_hasher = PasswordHasher()

# auto_error=False: a missing header is our 401 (the contract's code), not FastAPI's 403.
_bearer = HTTPBearer(auto_error=False)

NOT_SIGNED_IN = "Please sign in again."

# The backend's existing name for the X-Timezone dependency.
get_request_timezone = get_request_zone


def hash_password(password: str) -> str:
    return _hasher.hash(password)


@lru_cache
def _dummy_hash() -> str:
    return _hasher.hash("no account has this password")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return _hasher.verify(hashed_password, plain_password)
    except (VerificationError, InvalidHashError):
        return False


def burn_password_check(plain_password: str) -> None:
    """Spends the time of a real check when no account matches the email,
    so the response time doesn't reveal which emails are registered."""
    verify_password(plain_password, _dummy_hash())


def create_access_token(student_id: uuid.UUID, settings: Settings | None = None) -> str:
    settings = settings or get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(student_id),
        "iat": now,
        "exp": now + timedelta(seconds=settings.ACCESS_TOKEN_EXPIRE_SECONDS),
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def decode_access_token(token: str, settings: Settings) -> uuid.UUID | None:
    """The student id in a valid, unexpired token, else None."""
    try:
        payload = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=[settings.ALGORITHM],
            options={"require": ["exp", "sub"]},
        )
        return uuid.UUID(str(payload["sub"]))
    except (jwt.PyJWTError, ValueError):
        return None


def get_app_settings(request: Request) -> Settings:
    """The settings the app was created with (`create_app(settings)`)."""
    return request.app.state.settings


AppSettings = Annotated[Settings, Depends(get_app_settings)]


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=NOT_SIGNED_IN,
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_student(
    settings: AppSettings,
    db: DbSession,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> Student:
    if credentials is None:
        raise _unauthorized()
    student_id = decode_access_token(credentials.credentials, settings)
    if student_id is None:
        raise _unauthorized()
    # A token of a deleted account is as invalid as an expired one.
    student = db.get(Student, student_id)
    if student is None:
        raise _unauthorized()
    return student


CurrentStudent = Annotated[Student, Depends(get_current_student)]
