from datetime import datetime, timezone
import pytest
from pydantic import ValidationError
from fastapi.testclient import TestClient
from app.main import app
from app.schemas import TaskCreate


def test_health_endpoint():
    # Bypass lifespan DB connection during unit test
    app.router.on_startup.clear()
    with TestClient(app) as client:
        response = client.get("/api/v1/health")
        assert response.status_code == 200
        assert response.json() == {
            "status": "ok",
            "service": "backend",
            "version": "0.4.0",
        }


def test_task_schema_validation():
    # Valid date-only task
    valid_task = TaskCreate(
        title="Software Engineering Report",
        category="Assignment",
        due_date_only=True,
        due_date="2026-12-05",
    )
    assert valid_task.priority.value == "medium"

    # Invalid: due_date_only=True without due_date or due_at
    with pytest.raises(ValidationError):
        TaskCreate(title="Missing date", due_date_only=True)

    # Invalid: naive datetime without timezone offset
    with pytest.raises(ValidationError):
        TaskCreate(title="Naive datetime", due_at=datetime(2026, 12, 5, 14, 0))

    # Valid: timezone-aware UTC datetime
    aware_task = TaskCreate(
        title="Exact deadline",
        due_at=datetime(2026, 12, 5, 14, 0, tzinfo=timezone.utc),
    )
    assert aware_task.due_at is not None
