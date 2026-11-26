import pytest
from pydantic import ValidationError

from app.schemas.proposal import ProposalResponse, TaskProposal


def test_valid_task_proposal():
    proposal = TaskProposal(
        title="Data Mining quiz",
        course="Data Mining",
        category="Quiz",
        priority="medium",
        due_date="2026-12-02",
        due_date_only=True,
        due_at=None,
    )

    assert proposal.title == "Data Mining quiz"
    assert proposal.category == "Quiz"
    assert proposal.priority == "medium"
    assert proposal.due_date == "2026-12-02"


def test_proposal_without_deadline():
    proposal = TaskProposal(
        title="Database project",
        category="Project",
    )

    assert proposal.due_date is None
    assert proposal.due_date_only is False
    assert proposal.due_at is None


def test_default_values():
    proposal = TaskProposal(title="Prepare presentation")

    assert proposal.category is None
    assert proposal.priority is None
    assert proposal.description is None
    assert proposal.course is None


def test_invalid_category():
    with pytest.raises(ValidationError):
        TaskProposal(
            title="Database assignment",
            category="Homework",
        )
        

def test_invalid_priority():
    with pytest.raises(ValidationError):
        TaskProposal(
            title="Database exam",
            priority="urgent",
        )


def test_proposal_response():
    response = ProposalResponse(
        proposals=[
            TaskProposal(
                title="Data Mining quiz",
                category="Quiz",
            )
        ],
        warnings=["No exact deadline was provided."],
    )

    assert len(response.proposals) == 1
    assert len(response.warnings) == 1


def test_empty_proposal_response():
    response = ProposalResponse()

    assert response.proposals == []
    assert response.warnings == []


def test_valid_due_date():
    proposal = TaskProposal(
        title="Database assignment",
        due_date="2026-12-01",
        due_date_only=True,
    )

    assert proposal.due_date == "2026-12-01"
    assert proposal.due_date_only is True
    

def test_invalid_due_date():
    with pytest.raises(ValidationError):
        TaskProposal(
            title="Database assignment",
            due_date="2026-02-30",
        )


def test_valid_due_at():
    proposal = TaskProposal(
        title="Database exam",
        due_date_only=False,
        due_at="2026-12-01T14:00:00Z",
    )

    assert proposal.due_at == "2026-12-01T14:00:00Z"
    assert proposal.due_date_only is False


def test_invalid_due_at():
    with pytest.raises(ValidationError):
        TaskProposal(
            title="Database exam",
            due_at="not-a-timestamp",
        )


def test_date_only_deadline_consistency():
    proposal = TaskProposal(
        title="Database assignment",
        due_date="2026-12-01",
        due_date_only=True,
        due_at=None,
    )

    assert proposal.due_date_only is True
    assert proposal.due_at is None


def test_timed_deadline_consistency():
    proposal = TaskProposal(
        title="Database exam",
        due_date=None,
        due_date_only=False,
        due_at="2026-12-01T14:00:00Z",
    )

    assert proposal.due_date is None
    assert proposal.due_date_only is False


def test_no_deadline_consistency():
    proposal = TaskProposal(
        title="Prepare presentation",
        due_date=None,
        due_date_only=False,
        due_at=None,
    )

    assert proposal.due_date is None
    assert proposal.due_date_only is False
    assert proposal.due_at is None


def test_reject_no_deadline_with_none_flag():
    with pytest.raises(ValidationError):
        TaskProposal(
            title="Prepare presentation",
            due_date=None,
            due_date_only=None,
            due_at=None,
        )


def test_reject_date_only_deadline_with_false_flag():
    with pytest.raises(ValidationError):
        TaskProposal(
            title="Database assignment",
            due_date="2026-12-01",
            due_date_only=False,
        )


def test_reject_timed_deadline_with_true_flag():
    with pytest.raises(ValidationError):
        TaskProposal(
            title="Database exam",
            due_date_only=True,
            due_at="2026-12-01T14:00:00Z",
        )


def test_reject_whitespace_only_title():
    with pytest.raises(ValidationError):
        TaskProposal(title="   ")


def test_title_whitespace_is_trimmed():
    proposal = TaskProposal(title="  Database Exam  ")

    assert proposal.title == "Database Exam"


def test_reject_incorrect_due_date_format():
    with pytest.raises(ValidationError):
        TaskProposal(
            title="Database Exam",
            due_date="02-12-2026",
        )


def test_proposal_with_only_title():
    proposal = TaskProposal(title="Database assignment")

    assert proposal.title == "Database assignment"
    assert proposal.description is None
    assert proposal.course is None
    assert proposal.category is None
    assert proposal.priority is None
    assert proposal.due_date is None
    assert proposal.due_date_only is False
    assert proposal.due_at is None
    assert proposal.evidence is None
    assert proposal.source_document_id is None


def test_valid_due_at_with_timezone_offset():
    proposal = TaskProposal(
        title="Database exam",
        due_date_only=False,
        due_at="2026-12-01T14:00:00+03:00",
    )

    assert proposal.due_at == "2026-12-01T14:00:00+03:00"


def test_reject_due_at_without_timezone_offset():
    with pytest.raises(ValidationError):
        TaskProposal(
            title="Database exam",
            due_date_only=False,
            due_at="2026-12-01T14:00:00",
        )


def test_reject_date_only_deadline_without_flag():
    with pytest.raises(ValidationError):
        TaskProposal(
            title="Database assignment",
            due_date="2026-12-01",
        )


def test_timed_deadline_defaults_to_false():
    proposal = TaskProposal(
        title="Database exam",
        due_at="2026-12-01T14:00:00+03:00",
    )

    assert proposal.due_date_only is False