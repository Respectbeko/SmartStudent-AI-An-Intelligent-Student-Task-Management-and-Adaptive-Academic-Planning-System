from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)

def test_auth_and_task_isolation():
    # 1. Register Student A & Student B
    client.post("/api/v1/auth/register", json={"email": "a@test.com", "full_name": "Student A", "password": "password123"})
    client.post("/api/v1/auth/register", json={"email": "b@test.com", "full_name": "Student B", "password": "password123"})

    token_a = client.post("/api/v1/auth/login", json={"email": "a@test.com", "password": "password123"}).json()["access_token"]
    token_b = client.post("/api/v1/auth/login", json={"email": "b@test.com", "password": "password123"}).json()["access_token"]

    # 2. Student A creates a date-only task in Europe/Istanbul
    res = client.post(
        "/api/v1/tasks",
        json={"title": "Data Mining Quiz", "category": "Quiz", "due_date_only": True, "due_date": "2026-12-02"},
        headers={"Authorization": f"Bearer {token_a}", "X-Timezone": "Europe/Istanbul"}
    )
    assert res.status_code == 201
    task_id = res.json()["id"]
    assert res.json()["due_at"] == "2026-12-02T20:59:00Z"  # 23:59 Istanbul -> 20:59 UTC

    # 3. Student B cannot access Student A's task
    res_b = client.get(f"/api/v1/tasks/{task_id}", headers={"Authorization": f"Bearer {token_b}"})
    assert res_b.status_code == 404

    # 4. PATCH explicit null clears description
    patch_res = client.patch(
        f"/api/v1/tasks/{task_id}",
        json={"description": None},
        headers={"Authorization": f"Bearer {token_a}"}
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["description"] is None
