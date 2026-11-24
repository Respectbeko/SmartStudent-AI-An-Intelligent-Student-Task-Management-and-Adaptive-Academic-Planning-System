from datetime import datetime, timedelta, timezone
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models import Student, ProposedTask, TaskCategory, TaskPriority

SQLALCHEMY_TEST_URL = "sqlite://"
engine = create_engine(
    SQLALCHEMY_TEST_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(autouse=True)
def setup_test_db():
    Base.metadata.create_all(bind=engine)
    app.dependency_overrides[get_db] = override_get_db
    yield
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)


def test_full_sprint2_workflow():
    with TestClient(app) as client:
        # 1. Register & duplicate email check (409)
        r1 = client.post(
            "/api/v1/auth/register",
            json={"email": "jasim@test.com", "full_name": "Jasim", "password": "password123"},
        )
        assert r1.status_code == 201
        r_dup = client.post(
            "/api/v1/auth/register",
            json={"email": "jasim@test.com", "full_name": "Jasim", "password": "password123"},
        )
        assert r_dup.status_code == 409

        # 2. JSON Login -> bearer token + expires_in
        login = client.post(
            "/api/v1/auth/login",
            json={"email": "jasim@test.com", "password": "password123"},
        )
        assert login.status_code == 200
        token_a = login.json()["access_token"]
        assert login.json()["expires_in"] == 86400

        # 3. GET /users/me & 401 when unauthenticated
        me = client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {token_a}"})
        assert me.status_code == 200
        assert me.json()["email"] == "jasim@test.com"
        assert client.get("/api/v1/tasks").status_code == 401

        # 4. Date-only task stored as 23:59 in X-Timezone (Europe/Istanbul = UTC+3 -> 20:59Z)
        create_res = client.post(
            "/api/v1/tasks",
            json={
                "title": "Data Mining Quiz",
                "description": "Chapters 1-3",
                "course": "CS401",
                "category": "Quiz",
                "due_date_only": True,
                "due_date": "2026-12-02",
            },
            headers={"Authorization": f"Bearer {token_a}", "X-Timezone": "Europe/Istanbul"},
        )
        assert create_res.status_code == 201
        task = create_res.json()
        task_id = task["id"]
        assert task["due_at"] == "2026-12-02T20:59:00Z"
        assert task["due_date"] == "2026-12-02"

        # 5. Student isolation: Student B gets 404 on Student A's task
        client.post(
            "/api/v1/auth/register",
            json={"email": "other@test.com", "full_name": "Other", "password": "password123"},
        )
        token_b = client.post(
            "/api/v1/auth/login",
            json={"email": "other@test.com", "password": "password123"},
        ).json()["access_token"]
        assert (
            client.get(f"/api/v1/tasks/{task_id}", headers={"Authorization": f"Bearer {token_b}"}).status_code
            == 404
        )

        # 6. PATCH explicit null clears description, course, and due_at while preserving title
        patch_res = client.patch(
            f"/api/v1/tasks/{task_id}",
            json={"description": None, "course": None, "due_at": None},
            headers={"Authorization": f"Bearer {token_a}"},
        )
        assert patch_res.status_code == 200
        patched = patch_res.json()
        assert patched["title"] == "Data Mining Quiz"
        assert patched["description"] is None
        assert patched["course"] is None
        assert patched["due_at"] is None
        assert patched["due_date_only"] is False

        # 7. Proposal confirmation (all-or-nothing + 409 on replay)
        db = TestingSessionLocal()
        student_a = db.query(Student).filter(Student.email == "jasim@test.com").first()
        prop = ProposedTask(
            student_id=student_a.id,
            title="Confirmed AI Task",
            category=TaskCategory.PROJECT,
            priority=TaskPriority.HIGH,
            expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
        )
        db.add(prop)
        db.commit()
        db.refresh(prop)
        prop_id = str(prop.id)
        db.close()

        confirm_res = client.post(
            "/api/v1/tasks/proposals/confirm",
            json={"proposal_ids": [prop_id]},
            headers={"Authorization": f"Bearer {token_a}"},
        )
        assert confirm_res.status_code == 201
        assert confirm_res.json()[0]["title"] == "Confirmed AI Task"

        # Confirming the same proposal twice returns 409 Conflict
        replay_res = client.post(
            "/api/v1/tasks/proposals/confirm",
            json={"proposal_ids": [prop_id]},
            headers={"Authorization": f"Bearer {token_a}"},
        )
        assert replay_res.status_code == 409

        # 8. MCP endpoint rejects unauthorized requests with 401
        assert client.post("/mcp").status_code == 401
