from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, ConfigDict, EmailStr, Field, StringConstraints

from app.models import EMAIL_MAX

PASSWORD_MIN = 8
PASSWORD_MAX = 128
FULL_NAME_MIN = 2
FULL_NAME_MAX = 100
LOGIN_INPUT_MAX = 1024


def _normalize_email(value: Any) -> Any:
    # Emails are matched case-insensitively, so they're stored lower-cased.
    return value.strip().lower() if isinstance(value, str) else value


Email = Annotated[EmailStr, BeforeValidator(_normalize_email), Field(max_length=EMAIL_MAX)]
# Passwords are never trimmed: spaces are part of the password.
Password = Annotated[str, Field(min_length=PASSWORD_MIN, max_length=PASSWORD_MAX)]
FullName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=FULL_NAME_MIN, max_length=FULL_NAME_MAX),
]


class StudentCreate(BaseModel):
    """POST auth/register."""

    email: Email
    password: Password
    full_name: FullName


class StudentLogin(BaseModel):
    """POST auth/login (JSON, not form data).

    Neither field is checked against the registration rules: a malformed email
    or an over-long password simply matches no account, which the endpoint
    answers with 401, like a wrong password (the app then shows "Wrong email or
    password"). The bounds only cap the input size.
    """

    email: Annotated[
        str, BeforeValidator(_normalize_email), Field(min_length=1, max_length=LOGIN_INPUT_MAX)
    ]
    password: Annotated[str, Field(min_length=1, max_length=LOGIN_INPUT_MAX)]


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class StudentResponse(BaseModel):
    """User, as returned by auth/register and users/me."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    full_name: str
