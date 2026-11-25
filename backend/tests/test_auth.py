"""auth/register, auth/login, users/me and the bearer token (contract "Health and auth")."""

import uuid
from datetime import datetime, timedelta, timezone

import jwt
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.models import Student
from app.security import create_access_token, hash_password, verify_password
from tests.conftest import PASSWORD, TEST_SECRET, register, sign_in

REGISTER = "/api/v1/auth/register"
LOGIN = "/api/v1/auth/login"
ME = "/api/v1/users/me"


def test_register_returns_the_user_without_the_password(api: TestClient) -> None:
    response = api.post(
        REGISTER, json={"email": "Ada@Uni.edu ", "password": PASSWORD, "full_name": " Ada "}
    )
    assert response.status_code == 201
    body = response.json()
    assert set(body) == {"id", "email", "full_name"}
    assert body["email"] == "ada@uni.edu"
    assert body["full_name"] == "Ada"
    uuid.UUID(body["id"])


def test_the_password_is_stored_hashed(api: TestClient, engine: Engine) -> None:
    register(api)
    with Session(engine) as session:
        stored = session.scalar(select(Student.hashed_password))
    assert stored is not None and PASSWORD not in stored
    assert stored.startswith("$argon2")


def test_a_taken_email_is_409_whatever_its_case(api: TestClient) -> None:
    register(api, "ada@uni.edu")
    response = api.post(
        REGISTER, json={"email": "ADA@uni.edu", "password": PASSWORD, "full_name": "Ada Two"}
    )
    assert response.status_code == 409
    assert "already exists" in response.json()["detail"]


def test_register_rules_are_422_with_readable_messages(api: TestClient) -> None:
    response = api.post(REGISTER, json={"email": "ada@uni.edu", "password": "s3cr3t", "full_name": "A"})
    assert response.status_code == 422
    messages = [error["msg"] for error in response.json()["detail"]]
    assert "Password must have at least 8 characters." in messages
    assert "Name must have at least 2 characters." in messages
    # The rejected password is never echoed back.
    assert "s3cr3t" not in response.text


def test_login_returns_a_24_hour_bearer_token(api: TestClient) -> None:
    register(api)
    response = api.post(LOGIN, json={"email": " ADA@uni.edu", "password": PASSWORD})
    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 86400
    claims = jwt.decode(body["access_token"], TEST_SECRET, algorithms=["HS256"])
    assert claims["exp"] - claims["iat"] == 86400


def test_a_wrong_password_and_an_unknown_email_get_the_same_401(api: TestClient) -> None:
    register(api)
    wrong_password = api.post(LOGIN, json={"email": "ada@uni.edu", "password": PASSWORD + "x"})
    unknown_email = api.post(LOGIN, json={"email": "nobody@uni.edu", "password": PASSWORD})
    assert wrong_password.status_code == unknown_email.status_code == 401
    assert wrong_password.json() == unknown_email.json() == {"detail": "Wrong email or password."}


def test_login_doesnt_apply_the_register_rules(api: TestClient) -> None:
    # A malformed email or a very long password simply matches no account.
    for body in ({"email": "not-an-email", "password": "x"}, {"email": "a@b.c", "password": "x" * 500}):
        assert api.post(LOGIN, json=body).status_code == 401


def test_login_takes_json_not_form_data(api: TestClient) -> None:
    register(api)
    response = api.post(LOGIN, data={"username": "ada@uni.edu", "password": PASSWORD})
    assert response.status_code == 422


def test_users_me_returns_the_signed_in_student(api: TestClient, ada: dict[str, str]) -> None:
    response = api.get(ME, headers=ada)
    assert response.status_code == 200
    assert response.json()["email"] == "ada@uni.edu"


def test_users_me_with_the_token_passed_right_after_login(api: TestClient) -> None:
    # What the app does: login, then users/me with the new token in the header.
    register(api)
    token = api.post(LOGIN, json={"email": "ada@uni.edu", "password": PASSWORD}).json()["access_token"]
    assert api.get(ME, headers={"Authorization": f"Bearer {token}"}).json()["full_name"] == "Ada Lovelace"


def _token(student_id: str, *, secret: str = TEST_SECRET, expires_in: timedelta = timedelta(hours=1)) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode({"sub": student_id, "iat": now, "exp": now + expires_in}, secret, algorithm="HS256")


def test_every_bad_token_is_401_never_403(api: TestClient, ada: dict[str, str]) -> None:
    student_id = api.get(ME, headers=ada).json()["id"]
    bad_headers = [
        {},
        {"Authorization": "Bearer"},
        {"Authorization": "Basic abc"},
        {"Authorization": "Bearer not-a-jwt"},
        {"Authorization": f"Bearer {_token(student_id, expires_in=timedelta(seconds=-1))}"},
        {"Authorization": f"Bearer {_token(student_id, secret='another-secret-that-is-long-enough-123')}"},
        {"Authorization": f"Bearer {_token('not-a-uuid')}"},
        {"Authorization": f"Bearer {_token(str(uuid.uuid4()))}"},  # no such student
    ]
    for headers in bad_headers:
        response = api.get(ME, headers=headers)
        assert response.status_code == 401, headers
        assert response.headers["www-authenticate"] == "Bearer"
        assert response.json() == {"detail": "Please sign in again."}


def test_a_token_without_an_expiry_is_rejected(api: TestClient, ada: dict[str, str]) -> None:
    student_id = api.get(ME, headers=ada).json()["id"]
    token = jwt.encode({"sub": student_id}, TEST_SECRET, algorithm="HS256")
    assert api.get(ME, headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_a_token_signed_with_none_is_rejected(api: TestClient, ada: dict[str, str]) -> None:
    student_id = api.get(ME, headers=ada).json()["id"]
    token = jwt.encode({"sub": student_id, "exp": 9999999999}, None, algorithm="none")
    assert api.get(ME, headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_a_deleted_account_signs_out(api: TestClient, engine: Engine) -> None:
    headers = sign_in(api)
    with Session(engine) as session:
        session.delete(session.scalar(select(Student)))
        session.commit()
    assert api.get(ME, headers=headers).status_code == 401


def test_password_helpers() -> None:
    hashed = hash_password("pässwörd with spaces " * 5)  # > 72 bytes: all of it counts
    assert verify_password("pässwörd with spaces " * 5, hashed)
    assert not verify_password("pässwörd with spaces " * 4 + "pässwörd with spaces", hashed)
    assert not verify_password("anything", "not a hash")


def test_create_access_token_uses_the_given_settings(settings) -> None:  # type: ignore[no-untyped-def]
    student_id = uuid.uuid4()
    claims = jwt.decode(create_access_token(student_id, settings), TEST_SECRET, algorithms=["HS256"])
    assert claims["sub"] == str(student_id)


def test_login_accepts_every_spelling_registration_accepts(api: TestClient) -> None:
    # Registration stores the normalized address (a punycode domain becomes
    # Unicode); login must normalize the same way.
    api.post(REGISTER, json={"email": "ada@xn--ni-wka.edu", "password": PASSWORD, "full_name": "Ada"})
    for spelling in ("ada@xn--ni-wka.edu", "Ada@\u00dcNI.edu", "ada@\u00fcni.edu"):
        response = api.post(LOGIN, json={"email": spelling, "password": PASSWORD})
        assert response.status_code == 200, ascii(spelling)
