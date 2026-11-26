
import json
from types import SimpleNamespace

from app.agents import task_extraction


def test_extract_task_proposals(monkeypatch):
    fake_response = {
        "proposals": [
            {
                "title": "Database Project",
                "description": None,
                "course": "Database Systems",
                "category": "Project",
                "priority": "high",
                "due_date": "2026-12-04",
                "due_date_only": True,
                "due_at": None,
                "evidence": "Database project by December 4",
                "source_document_id": None,
            }
        ],
        "warnings": [],
    }

    class FakeClient:
        def __init__(self, host, timeout=None):
            self.host = host
            self.timeout = timeout

        def chat(self, **kwargs):
            return SimpleNamespace(
                message=SimpleNamespace(
                    content=json.dumps(fake_response)
                )
            )

    monkeypatch.setattr(task_extraction, "Client", FakeClient)

    result = task_extraction.extract_task_proposals(
        student_text="I have a Database Systems project due December 4. It is high priority.",
        timezone_name="Europe/Istanbul",
        current_time_utc="2026-11-25T09:00:00Z",
    )

    assert len(result.proposals) == 1
    assert result.proposals[0].title == "Database Project"
    assert result.proposals[0].category == "Project"
    assert result.proposals[0].priority == "high"
    assert result.proposals[0].due_date == "2026-12-04"
    assert result.proposals[0].due_date_only is True
    assert result.proposals[0].evidence is None
    assert result.warnings == []

    print("\n--- TEST 1: SUCCESSFUL TASK EXTRACTION ---")
    print(result.proposals[0].model_dump_json(indent=4))
    print("Warnings:", result.warnings)


def test_extract_task_proposal_without_deadline(monkeypatch):
    fake_response = {
        "proposals": [
            {
                "title": "Database Exam Preparation",
                "description": None,
                "course": "Database Systems",
                "category": "Exam",
                "priority": "medium",
                "due_date": None,
                "due_date_only": False,
                "due_at": None,
                "evidence": "I need to prepare for my Database Systems exam",
                "source_document_id": None,
            }
        ],
        "warnings": [],
    }

    class FakeClient:
        def __init__(self, host, timeout=None):
            self.host = host
            self.timeout = timeout

        def chat(self, **kwargs):
            return SimpleNamespace(
                message=SimpleNamespace(
                    content=json.dumps(fake_response)
                )
            )

    monkeypatch.setattr(task_extraction, "Client", FakeClient)

    result = task_extraction.extract_task_proposals(
        student_text="I need to prepare for my Database Systems exam.",
        timezone_name="Europe/Istanbul",
        current_time_utc="2026-11-25T09:00:00Z",
    )

    assert len(result.proposals) == 1

    proposal = result.proposals[0]

    assert proposal.title == "Database Exam Preparation"
    assert proposal.category == "Exam"
    assert proposal.due_date is None
    assert proposal.due_date_only is False
    assert proposal.due_at is None
    assert result.warnings == []

    print("\n--- TEST 2: TASK WITHOUT DEADLINE ---")
    print(proposal.model_dump_json(indent=4))
    print("Warnings:", result.warnings)


def test_extract_task_proposals_empty_message(monkeypatch):
    def unexpected_client_call(*args, **kwargs):
        raise AssertionError(
            "Ollama should not be called for an empty message."
        )

    monkeypatch.setattr(
        task_extraction,
        "Client",
        unexpected_client_call,
    )

    result = task_extraction.extract_task_proposals(
        student_text="",
        timezone_name="Europe/Istanbul",
        current_time_utc="2026-11-25T09:00:00Z",
    )

    assert result.proposals == []
    assert result.warnings == []

    print("\n--- TEST 3: EMPTY MESSAGE ---")
    print("Proposals:", result.proposals)
    print("Warnings:", result.warnings)
    print("Ollama called: No")


def test_extract_task_proposals_invalid_response(monkeypatch):
    fake_response = {
        "proposals": [
            {
                "title": "Database Project",
                "category": "Homework",
                "priority": "high",
            }
        ],
        "warnings": [],
    }

    class FakeClient:
        def __init__(self, host, timeout=None):
            self.host = host
            self.timeout = timeout

        def chat(self, **kwargs):
            return SimpleNamespace(
                message=SimpleNamespace(
                    content=json.dumps(fake_response)
                )
            )

    monkeypatch.setattr(task_extraction, "Client", FakeClient)

    result = task_extraction.extract_task_proposals(
        student_text="I have a Database Project.",
        timezone_name="Europe/Istanbul",
        current_time_utc="2026-11-25T09:00:00Z",
    )

    assert result.proposals == []
    assert len(result.warnings) == 1
    assert "could not be validated" in result.warnings[0].lower()

    print("\n--- TEST 4: INVALID AI RESPONSE ---")
    print("Proposals:", result.proposals)
    print("Warnings:", result.warnings)


def test_build_time_context_istanbul_timezone():
    result = task_extraction._build_time_context(
        timezone_name="Europe/Istanbul",
        current_time_utc="2026-11-25T09:00:00Z",
    )

    assert "2026-11-25T09:00:00+00:00" in result
    assert "Europe/Istanbul" in result
    assert "2026-11-25T12:00:00+03:00" in result

    print("\n--- TEST 5: TIMEZONE CONVERSION ---")
    print(result)
