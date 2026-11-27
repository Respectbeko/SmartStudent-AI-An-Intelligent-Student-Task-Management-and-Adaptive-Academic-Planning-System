import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app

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


def test_sprint3_async_study_plan_and_unscheduled_reasons():
    with TestClient(app) as client:
        # 1. Register & Login Student A
        client.post(
            "/api/v1/auth/register",
            json={"email": "planner@test.com", "full_name": "Planner Student", "password": "password123"},
        )
        token_a = client.post(
            "/api/v1/auth/login",
            json={"email": "planner@test.com", "password": "password123"},
        ).json()["access_token"]
        headers_a = {"Authorization": f"Bearer {token_a}", "X-Timezone": "Europe/Istanbul"}

        # 2. Set student weekly availability (Monday 18:00 - 20:00)
        avail_res = client.put(
            "/api/v1/availability",
            json={"slots": [{"day_of_week": 0, "start_time": "18:00", "end_time": "20:00"}]},
            headers=headers_a,
        )
        assert avail_res.status_code == 200
        assert len(avail_res.json()) == 1

        # 3. Create two tasks: one fits (90 mins), one exceeds available time (600 mins)
        t1 = client.post(
            "/api/v1/tasks",
            json={
                "title": "Algorithms Homework",
                "category": "Assignment",
                "priority": "high",
                "estimated_minutes": 90,
                "due_date_only": True,
                "due_date": "2026-12-05",
            },
            headers=headers_a,
        ).json()

        t2 = client.post(
            "/api/v1/tasks",
            json={
                "title": "Massive Graduation Thesis Draft",
                "category": "Project",
                "priority": "medium",
                "estimated_minutes": 600,
                "due_date_only": True,
                "due_date": "2026-12-05",
            },
            headers=headers_a,
        ).json()

        # 4. Trigger async study plan generation (202 Accepted)
        # 2026-11-30 is Monday (day_of_week=0)
        gen_res = client.post(
            "/api/v1/study-plans/generate",
            json={
                "start_date": "2026-11-30",
                "end_date": "2026-12-02",
                # daily_study_minutes omitted -> defaults to 120
                # task_ids omitted -> defaults to null (all open tasks)
            },
            headers=headers_a,
        )
        assert gen_res.status_code == 202
        job = gen_res.json()
        job_id = job["id"]
        assert job["type"] == "study_plan_generation"

        # 5. Poll GET /jobs/{id} (TestClient runs BackgroundTasks synchronously before returning)
        poll_res = client.get(f"/api/v1/jobs/{job_id}", headers=headers_a)
        assert poll_res.status_code == 200
        job_data = poll_res.json()
        assert job_data["status"] == "succeeded"
        plan_id = job_data["result_id"]
        assert plan_id is not None

        # 6. Fetch generated study plan and verify sessions + unscheduled[].reason
        plan_res = client.get(f"/api/v1/study-plans/{plan_id}", headers=headers_a)
        assert plan_res.status_code == 200
        plan = plan_res.json()
        assert plan["daily_study_minutes"] == 120
        assert len(plan["sessions"]) >= 1
        assert plan["sessions"][0]["task_id"] == t1["id"]
        assert plan["sessions"][0]["duration_minutes"] == 90

        # Verify unscheduled task has free-text reason
        assert len(plan["unscheduled"]) == 1
        assert plan["unscheduled"][0]["task_id"] == t2["id"]
        assert isinstance(plan["unscheduled"][0]["reason"], str)
        assert len(plan["unscheduled"][0]["reason"]) > 10

        # 7. Mark a study session completed
        session_id = plan["sessions"][0]["id"]
        complete_res = client.patch(
            f"/api/v1/study-plans/sessions/{session_id}",
            json={"is_completed": True},
            headers=headers_a,
        )
        assert complete_res.status_code == 200
        assert complete_res.json()["is_completed"] is True

        # 8. Verify tenant isolation (another student cannot read job or plan)
        client.post(
            "/api/v1/auth/register",
            json={"email": "intruder@test.com", "full_name": "Intruder", "password": "password123"},
        )
        token_b = client.post(
            "/api/v1/auth/login",
            json={"email": "intruder@test.com", "password": "password123"},
        ).json()["access_token"]
        headers_b = {"Authorization": f"Bearer {token_b}"}

        assert client.get(f"/api/v1/jobs/{job_id}", headers=headers_b).status_code == 404
        assert client.get(f"/api/v1/study-plans/{plan_id}", headers=headers_b).status_code == 404
