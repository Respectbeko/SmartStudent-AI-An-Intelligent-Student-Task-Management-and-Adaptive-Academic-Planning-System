"""Health and auth (contract "Health and auth"): auth/register, auth/login, users/me."""

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.database import DbSession
from app.models import Student
from app.schemas import StudentCreate, StudentLogin, StudentResponse, TokenResponse
from app.security import (
    AppSettings,
    CurrentStudent,
    burn_password_check,
    create_access_token,
    hash_password,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["Auth"])
users_router = APIRouter(prefix="/users", tags=["Users"])

EMAIL_TAKEN = "An account with this email already exists. Sign in instead."
WRONG_CREDENTIALS = "Wrong email or password."


@router.post("/register", response_model=StudentResponse, status_code=status.HTTP_201_CREATED)
def register(payload: StudentCreate, db: DbSession) -> Student:
    """Creates the account. The app signs in right afterwards (auth/login)."""
    # The email is already lower-cased by StudentCreate.
    if db.scalar(select(Student.id).where(Student.email == payload.email)) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=EMAIL_TAKEN)
    student = Student(
        email=payload.email,
        full_name=payload.full_name,
        hashed_password=hash_password(payload.password),
    )
    db.add(student)
    try:
        db.commit()
    except IntegrityError:
        # Two registrations with the same email at the same time.
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, detail=EMAIL_TAKEN) from None
    return student


@router.post("/login", response_model=TokenResponse)
def login(payload: StudentLogin, db: DbSession, settings: AppSettings) -> TokenResponse:
    """JSON login (not form data), agreed in v0.3."""
    student = db.scalar(select(Student).where(Student.email == payload.email))
    if student is None:
        burn_password_check(payload.password)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail=WRONG_CREDENTIALS)
    if not verify_password(payload.password, student.hashed_password):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail=WRONG_CREDENTIALS)
    return TokenResponse(
        access_token=create_access_token(student.id, settings),
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_SECONDS,
    )


@users_router.get("/me", response_model=StudentResponse)
def get_me(current_student: CurrentStudent) -> Student:
    return current_student
