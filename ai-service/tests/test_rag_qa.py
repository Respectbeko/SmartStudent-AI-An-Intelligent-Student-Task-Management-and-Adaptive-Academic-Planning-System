"""Sprint 4 phase 2: answering from documents, grounding chat, and reading
tasks out of one document.

The document chunks are stored through the real pipeline into a temporary
ChromaDB directory with mocked embeddings, so the retrieval path is really
exercised without a model. One test marked `ollama` runs the whole path
against the real embedding model and the real fixture.
"""

import json
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import config, main
from app.agents import chat_reply, task_extraction, workflow
from app.errors import AI_UNAVAILABLE
from app.rag import ingest_document, qa, retriever, store


FIXTURES = Path(__file__).parent / "fixtures"
SYLLABUS = FIXTURES / "sample_syllabus.pdf"

STUDENT_ID = "3f8c2a4e-9b1d-4c7e-8a2f-6d5b4c3a2e1f"
OTHER_STUDENT_ID = "9a7b6c5d-4e3f-4a3b-9c8d-7e6f5a4b2d"
DOCUMENT_ID = "5b1c9d3e-2f4a-4a6b-8c7d-9e0f1a2b3c4d"
SECOND_DOCUMENT_ID = "6c2d0e4f-3a5b-4b6c-9d8e-0f1a2b3c4d5e"
INTERNAL_KEY = "test-internal-key-not-a-real-secret"

HEADERS = {
    "X-Internal-API-Key": INTERNAL_KEY,
    "X-Student-ID": STUDENT_ID,
    "X-Timezone": "Europe/Istanbul",
}

PDF = "application/pdf"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

# A fixed dimension, so no model is needed.
VECTOR = [0.1, 0.2, 0.3, 0.4]

SYLLABUS_QUESTION = (
    "What percentage of the final grade is the midterm exam, "
    "and which chapters does it cover?"
)

# Verbatim from the fixture, so evidence survives the check.
VERBATIM_EVIDENCE = "Midterm Exam: 30% of the final grade"

# Made up by nobody: the document never says it.
HALLUCINATED_EVIDENCE = "The midterm exam is worth 90 percent of the grade"

TIME = "2026-11-25T09:00:00Z"
ZONE = "Europe/Istanbul"


@pytest.fixture
def chroma(monkeypatch, tmp_path):
    """A temporary ChromaDB directory with the shared fake embeddings."""

    monkeypatch.setattr(config, "CHROMA_PERSIST_DIR", str(tmp_path / "chroma"))
    monkeypatch.setattr(config, "INTERNAL_API_KEY", INTERNAL_KEY)
    store.reset_client()

    def fake_embed_texts(texts, **_):
        return [VECTOR for _ in texts]

    # The pipeline and the retriever both take their embeddings from here.
    monkeypatch.setattr("app.rag.embed_texts", fake_embed_texts)
    monkeypatch.setattr(retriever, "embed_texts", fake_embed_texts)

    yield tmp_path / "chroma"
    store.reset_client()


def _fake_ollama(monkeypatch, content, **options):
    captured = {}

    class FakeClient:
        def __init__(self, host, timeout=None):
            captured["timeout"] = timeout

        def chat(self, **kwargs):
            captured.update(kwargs)
            return SimpleNamespace(message=SimpleNamespace(content=content))

    monkeypatch.setattr(task_extraction, "Client", FakeClient)
    return captured


def _answer_form(answer, quote=VERBATIM_EVIDENCE, asked_for="the midterm weight"):
    """What the model writes for a document question: the answer form."""

    return json.dumps(
        {"asked_for": asked_for, "quote": quote, "answer": answer}
    )


def _ingest(content, content_type, filename="syllabus.pdf",
            document_id=DOCUMENT_ID, student_id=STUDENT_ID):
    """Store a document through the real pipeline, with fake embeddings."""

    return ingest_document(
        content=content,
        content_type=content_type,
        filename=filename,
        student_id=student_id,
        document_id=document_id,
    )


def _ask(question=SYLLABUS_QUESTION, document_ids=None, student_id=None):
    client = TestClient(main.app)
    return client.post(
        "/internal/v1/ask",
        headers={
            **HEADERS,
            **({"X-Student-ID": student_id} if student_id else {}),
        },
        json={
            "student_id": student_id or STUDENT_ID,
            "question": question,
            "document_ids": document_ids,
            "timezone": ZONE,
            "current_time_utc": TIME,
        },
    )


def _docx_bytes():
    from docx import Document

    document = Document()
    document.add_heading("Week 7 - Midterm Exam", level=1)
    document.add_paragraph("The midterm exam is worth 30 percent.")
    target = __import__("io").BytesIO()
    document.save(target)
    return target.getvalue()


# --- the retrieval pieces ---------------------------------------------------


def test_an_empty_document_list_searches_nothing(monkeypatch):
    def unexpected_query(**kwargs):
        raise AssertionError("ChromaDB must not be searched")

    monkeypatch.setattr(store, "query_document_chunks", unexpected_query)

    assert retriever.retrieve_relevant_chunks(
        STUDENT_ID, "any question", document_ids=[]
    ) == []


def test_a_distant_chunk_is_not_evidence(monkeypatch):
    monkeypatch.setattr(retriever, "embed_texts", lambda texts, **_: [VECTOR])

    hits = [
        {
            "chunk_id": "a",
            "text": "The midterm exam is worth 30 percent.",
            "metadata": {
                "document_id": DOCUMENT_ID,
                "filename": "syllabus.pdf",
                "location": "page 1",
                "page": 1,
            },
            "distance": 0.1,
        },
        {
            "chunk_id": "b",
            "text": "A faraway chunk about something else.",
            "metadata": {
                "document_id": DOCUMENT_ID,
                "filename": "syllabus.pdf",
                "location": "page 2",
                "page": 2,
            },
            "distance": 0.95,
        },
    ]

    monkeypatch.setattr(
        retriever, "query_document_chunks", lambda **kwargs: hits
    )

    chunks = retriever.retrieve_relevant_chunks(
        STUDENT_ID, SYLLABUS_QUESTION
    )

    assert [chunk.chunk_id for chunk in chunks] == ["a"]
    assert chunks[0].page == 1
    assert chunks[0].location == "page 1"
    assert chunks[0].document_id == DOCUMENT_ID


def test_a_hit_without_a_distance_is_not_evidence(monkeypatch):
    monkeypatch.setattr(retriever, "embed_texts", lambda texts, **_: [VECTOR])
    monkeypatch.setattr(
        retriever,
        "query_document_chunks",
        lambda **kwargs: [
            {
                "chunk_id": "a",
                "text": "Some text.",
                "metadata": {"document_id": DOCUMENT_ID},
                "distance": None,
            }
        ],
    )

    assert retriever.retrieve_relevant_chunks(STUDENT_ID, "question") == []


def test_the_configured_cut_off_is_used(monkeypatch):
    monkeypatch.setattr(retriever, "embed_texts", lambda texts, **_: [VECTOR])
    monkeypatch.setattr(config, "RETRIEVAL_MAX_DISTANCE", 0.5)

    hits = [
        {
            "chunk_id": "a",
            "text": "text",
            "metadata": {"document_id": DOCUMENT_ID},
            "distance": 0.6,
        }
    ]
    monkeypatch.setattr(
        retriever, "query_document_chunks", lambda **kwargs: hits
    )

    assert retriever.retrieve_relevant_chunks(STUDENT_ID, "question") == []


def test_a_snippet_is_cut(monkeypatch):
    long_text = " ".join(["word"] * 500)

    assert len(retriever.chunk_snippet(long_text)) == retriever.SNIPPET_MAX


def test_the_search_is_always_scoped_to_the_student(monkeypatch):
    """The filter carries the student, and the documents when they're named."""

    assert store._where_documents(STUDENT_ID, None) == {
        "student_id": STUDENT_ID
    }
    assert store._where_documents(STUDENT_ID, []) == {
        "$and": [
            {"student_id": STUDENT_ID},
            {"document_id": {"$in": []}},
        ]
    }
    assert store._where_documents(STUDENT_ID, [DOCUMENT_ID, SECOND_DOCUMENT_ID]) == {
        "$and": [
            {"student_id": STUDENT_ID},
            {
                "document_id": {
                    "$in": [DOCUMENT_ID, SECOND_DOCUMENT_ID]
                }
            },
        ]
    }


def test_the_retriever_hands_the_documents_to_the_store(monkeypatch):
    captured = {}

    def fake_query(**kwargs):
        captured.update(kwargs)
        return []

    monkeypatch.setattr(retriever, "embed_texts", lambda texts, **_: [VECTOR])
    monkeypatch.setattr(retriever, "query_document_chunks", fake_query)

    retriever.retrieve_relevant_chunks(
        STUDENT_ID, "question", document_ids=[DOCUMENT_ID], top_k=3
    )

    assert captured["student_id"] == STUDENT_ID
    assert captured["document_ids"] == [DOCUMENT_ID]
    assert captured["top_k"] == 3


def test_an_empty_document_list_never_reaches_the_store(monkeypatch):
    def unexpected_query(*args, **kwargs):
        raise AssertionError("ChromaDB must not be searched")

    monkeypatch.setattr(retriever, "embed_texts", unexpected_query)
    monkeypatch.setattr(retriever, "query_document_chunks", unexpected_query)

    assert retriever.retrieve_relevant_chunks(
        STUDENT_ID, "question", document_ids=[]
    ) == []


def test_stored_chunks_are_read_back_in_document_order(chroma):
    _ingest(SYLLABUS.read_bytes(), PDF)

    chunks = store.get_document_chunks(STUDENT_ID, DOCUMENT_ID)

    assert [chunk.location for chunk in chunks] == ["page 1", "page 2"]
    assert [chunk.page for chunk in chunks] == [1, 2]


# --- POST /internal/v1/ask -------------------------------------------------


def test_a_grounded_answer_carries_its_citations(chroma, monkeypatch):
    _ingest(SYLLABUS.read_bytes(), PDF)
    _fake_ollama(
        monkeypatch,
        _answer_form(
            "The midterm exam is 30% of the final grade "
            "and covers Chapters 1 to 3."
        ),
    )

    response = _ask()

    assert response.status_code == 200
    body = response.json()

    assert body["status"] == "answered"
    assert "30%" in body["answer"]

    # The citation fields the backend reads.
    citation = body["citations"][0]
    assert citation["document_id"] == DOCUMENT_ID
    assert citation["filename"] == "syllabus.pdf"
    assert citation["page"] == 1
    assert citation["location"] == "page 1"
    assert citation["excerpt"]
    # A PDF page number is published, a DOCX one would be null.
    assert body["citations"][0]["page"] is not None


def test_the_prompt_carries_numbered_excerpts(monkeypatch, chroma):
    _ingest(SYLLABUS.read_bytes(), PDF)
    captured = _fake_ollama(monkeypatch, _answer_form("The answer."))

    _ask()

    user = captured["messages"][-1]["content"]
    assert user.startswith("Excerpts from the student's documents:")
    assert "[1] syllabus.pdf (page 1):" in user

    system = captured["messages"][0]["content"]
    assert "Use ONLY the excerpts" in system
    assert captured["format"] == qa.ModelAnswer.model_json_schema()
    assert captured["options"]["temperature"] == 0.1
    assert captured["options"]["num_predict"] == qa.ANSWER_MAX_TOKENS


def test_a_docx_citation_has_no_page(chroma, monkeypatch):
    _ingest(_docx_bytes(), DOCX, filename="notes.docx")
    _fake_ollama(
        monkeypatch,
        _answer_form(
            "The midterm exam is worth 30 percent.",
            quote="The midterm exam is worth 30 percent.",
        ),
    )

    response = _ask()

    assert response.status_code == 200
    assert response.json()["status"] == "answered"
    assert response.json()["citations"][0]["page"] is None
    assert response.json()["citations"][0]["filename"] == "notes.docx"


def test_no_documents_at_all_is_an_honest_abstention(chroma):
    response = _ask()

    assert response.status_code == 200
    body = response.json()

    assert body["status"] == "insufficient_evidence"
    assert body["citations"] == []
    assert "couldn't find" in body["answer"].lower()


def test_an_empty_document_list_is_an_abstention(chroma):
    """`[]` means the student has no documents in play."""

    _ingest(SYLLABUS.read_bytes(), PDF)

    response = _ask(document_ids=[])

    assert response.status_code == 200
    body = response.json()

    assert body["status"] == "insufficient_evidence"
    assert body["citations"] == []


def test_a_document_that_does_not_answer_the_question_is_an_abstention(
    chroma, monkeypatch
):
    _ingest(SYLLABUS.read_bytes(), PDF)
    _fake_ollama(
        monkeypatch,
        _answer_form(
            "The documents do not mention the course's attendance policy.",
            quote="",
        ),
    )

    response = _ask("What is the attendance policy?")

    assert response.status_code == 200
    body = response.json()

    assert body["status"] == "insufficient_evidence"
    assert body["citations"] == []


def test_another_students_documents_are_never_reached(chroma, monkeypatch):
    """Student A asks, but only student B's documents exist."""

    _ingest(
        SYLLABUS.read_bytes(),
        PDF,
        student_id=OTHER_STUDENT_ID,
        document_id=DOCUMENT_ID,
    )
    _fake_ollama(monkeypatch, _answer_form("The answer."))

    response = _ask()

    assert response.status_code == 200
    body = response.json()

    # Nothing was found for this student, so nothing is answered.
    assert body["status"] == "insufficient_evidence"
    assert body["citations"] == []

    # And the store really does keep the other student's chunks.
    assert (
        store.count_document_chunks(OTHER_STUDENT_ID, DOCUMENT_ID) == 2
    )


def test_a_named_document_is_searched(chroma, monkeypatch):
    _ingest(SYLLABUS.read_bytes(), PDF, document_id=DOCUMENT_ID)
    _ingest(
        SYLLABUS.read_bytes(),
        PDF,
        document_id=SECOND_DOCUMENT_ID,
    )
    _fake_ollama(monkeypatch, _answer_form("The answer."))

    response = _ask(document_ids=[DOCUMENT_ID])

    assert response.status_code == 200
    assert response.json()["status"] == "answered"


def test_the_answer_is_plain_text(monkeypatch, chroma):
    _ingest(SYLLABUS.read_bytes(), PDF)
    from app.agents.chat_reply import to_plain_text

    _fake_ollama(monkeypatch, _answer_form("## Answer\n- **30%** of the grade"))

    response = _ask()

    assert response.status_code == 200
    assert response.json()["answer"] == to_plain_text(
        "## Answer\n- **30%** of the grade"
    )


def test_an_unreachable_model_is_a_503(monkeypatch, chroma):
    _ingest(SYLLABUS.read_bytes(), PDF)

    class DownClient:
        def __init__(self, host, timeout=None):
            pass

        def chat(self, **kwargs):
            raise ConnectionError("refused")

    monkeypatch.setattr(task_extraction, "Client", DownClient)

    assert _ask().status_code == 503


def test_an_unreachable_store_is_a_503(monkeypatch, chroma):
    """The real store's error mapping is used, not a stand-in for it."""

    def broken_collection():
        raise RuntimeError("chroma is down")

    monkeypatch.setattr(store, "_collection", broken_collection)

    response = _ask()

    assert response.status_code == 503
    assert response.json() == {"detail": AI_UNAVAILABLE}


def test_ask_requires_the_key(monkeypatch):
    monkeypatch.setattr(config, "INTERNAL_API_KEY", INTERNAL_KEY)

    response = TestClient(main.app).post(
        "/internal/v1/ask",
        headers={"X-Student-ID": STUDENT_ID},
        json={
            "student_id": STUDENT_ID,
            "question": SYLLABUS_QUESTION,
            "timezone": ZONE,
            "current_time_utc": TIME,
        },
    )

    assert response.status_code == 401


def test_ask_rejects_a_student_mismatch(chroma, monkeypatch):
    # Fake embeddings and a temporary store: no Ollama, no real ./data/chroma.
    _fake_ollama(monkeypatch, _answer_form("The answer."))

    response = _ask(student_id=STUDENT_ID)
    other = {**HEADERS, "X-Student-ID": OTHER_STUDENT_ID}
    client = TestClient(main.app)
    mismatched = client.post(
        "/internal/v1/ask",
        headers=other,
        json={
            "student_id": STUDENT_ID,
            "question": SYLLABUS_QUESTION,
            "timezone": ZONE,
            "current_time_utc": TIME,
        },
    )

    assert response.status_code == 200
    assert mismatched.status_code == 400


def test_ask_rejects_an_unknown_document_id(monkeypatch, chroma):
    monkeypatch.setattr(config, "INTERNAL_API_KEY", INTERNAL_KEY)

    response = _ask(document_ids=["not-a-uuid"])

    assert response.status_code == 422
    assert "error_message" in response.json()


def test_ask_rejects_an_invalid_student_id(monkeypatch, chroma):
    monkeypatch.setattr(config, "INTERNAL_API_KEY", INTERNAL_KEY)

    response = _ask(student_id="not-a-uuid")

    # The body's student_id is checked against the header.
    assert response.status_code in (400, 422)


def test_ask_rejects_a_bad_timezone(monkeypatch, chroma):
    monkeypatch.setattr(config, "INTERNAL_API_KEY", INTERNAL_KEY)

    client = TestClient(main.app)
    response = client.post(
        "/internal/v1/ask",
        headers=HEADERS,
        json={
            "student_id": STUDENT_ID,
            "question": SYLLABUS_QUESTION,
            "timezone": "Not/AZone",
            "current_time_utc": TIME,
        },
    )

    assert response.status_code == 422


# --- document-grounded chat ------------------------------------------------


CHAT_BODY = {
    "student_id": STUDENT_ID,
    "conversation_id": "0b1c2d3e-4f5a-6b7c-8d9e-0f1a2b3c4d5e",
    "message": SYLLABUS_QUESTION,
    "history": [],
    "document_ids": None,
    "timezone": ZONE,
    "current_time_utc": TIME,
}


def _chat(chroma, monkeypatch, **overrides):
    monkeypatch.setattr(config, "INTERNAL_API_KEY", INTERNAL_KEY)

    captured = {}

    def fake_reply(**kwargs):
        captured.update(kwargs)
        return "The midterm exam is 30% of the final grade."

    monkeypatch.setattr(main, "generate_chat_reply", fake_reply)

    response = TestClient(main.app).post(
        "/internal/v1/chat",
        headers=HEADERS,
        json={**CHAT_BODY, **overrides},
    )

    return response, captured


def test_chat_is_grounded_in_the_documents(chroma, monkeypatch):
    _ingest(SYLLABUS.read_bytes(), PDF)

    response, captured = _chat(
        chroma,
        monkeypatch,
        document_ids=[DOCUMENT_ID],
    )

    assert response.status_code == 200
    body = response.json()

    assert "30%" in body["content"]
    assert body["citations"]
    assert body["citations"][0]["document_id"] == DOCUMENT_ID
    assert body["citations"][0]["page"] == 1
    # The reply generator really got the chunks.
    assert captured["document_chunks"]
    assert captured["document_chunks"][0].location == "page 1"


def test_chat_does_not_cite_pages_an_unrelated_reply_never_used(
    chroma, monkeypatch
):
    """Retrieval always finds the nearest chunks; a reply the model wrote
    from its own knowledge must not show them as its sources."""

    _ingest(SYLLABUS.read_bytes(), PDF)
    monkeypatch.setattr(config, "INTERNAL_API_KEY", INTERNAL_KEY)
    captured = {}

    def fake_reply(**kwargs):
        captured.update(kwargs)
        return "The capital of France is Paris."

    monkeypatch.setattr(main, "generate_chat_reply", fake_reply)

    response = TestClient(main.app).post(
        "/internal/v1/chat",
        headers=HEADERS,
        json={
            **CHAT_BODY,
            "message": "What is the capital of France?",
            "document_ids": [DOCUMENT_ID],
        },
    )

    assert response.status_code == 200
    assert response.json()["citations"] == []


def test_a_reply_uses_only_the_chunks_it_shares_words_with():
    lecture = retriever.RetrievedChunk(
        chunk_id="c1",
        document_id=DOCUMENT_ID,
        filename="lecture.pdf",
        page=10,
        location="page 10",
        text=(
            "A Petri net is a bipartite graph consisting of places and "
            "transitions. Tokens flow through the network, governed by the "
            "firing rule; the state is the distribution of tokens over places."
        ),
    )
    other = retriever.RetrievedChunk(
        chunk_id="c2",
        document_id=DOCUMENT_ID,
        filename="lecture.pdf",
        page=6,
        location="page 6",
        text="Business process modeling notation uses gateways for routing.",
    )
    petri_reply = (
        "A Petri net has places and transitions. Tokens flow between places, "
        "and the firing rule decides when a transition consumes and produces "
        "tokens, so the distribution of tokens is the state of the network."
    )

    assert qa.chunks_the_reply_uses(petri_reply, [lecture, other]) == [lecture]
    assert qa.chunks_the_reply_uses(
        "Argentina won the 2022 World Cup.", [lecture, other]
    ) == []
    # A short reply counts when most of its own words are in the chunk.
    assert qa.chunks_the_reply_uses(
        "Petri net tokens follow the firing rule.", [lecture, other]
    ) == [lecture]
    assert qa.chunks_the_reply_uses("", [lecture]) == []


def test_chat_keeps_the_excerpts_in_the_prompt(chroma, monkeypatch):
    """The real reply generator builds the prompt, so the excerpts in it
    are the ones the retrieval found."""

    _ingest(SYLLABUS.read_bytes(), PDF)
    monkeypatch.setattr(config, "INTERNAL_API_KEY", INTERNAL_KEY)

    captured = {}

    def fake_ollama(**kwargs):
        captured["system"] = kwargs["messages"][0]["content"]
        captured["user"] = kwargs["messages"][-1]["content"]
        return "An answer."

    monkeypatch.setattr(chat_reply, "_ollama_chat", fake_ollama)

    response = TestClient(main.app).post(
        "/internal/v1/chat",
        headers=HEADERS,
        json={**CHAT_BODY, "document_ids": [DOCUMENT_ID]},
    )

    assert response.status_code == 200
    assert "DOCUMENT EXCERPTS" in captured["system"]
    assert "Midterm Exam" in captured["system"]
    # The wording the model is allowed to read, not the old restriction.
    assert "cannot see the student's uploaded documents" not in captured["system"]


def test_chat_without_documents_has_no_citations(chroma, monkeypatch):
    response, captured = _chat(chroma, monkeypatch)

    assert response.status_code == 200
    assert response.json()["citations"] == []
    assert "document_chunks" not in captured


def test_a_task_question_with_documents_is_answered_from_them(
    chroma, monkeypatch
):
    """"What tasks are in this syllabus?" is not a new task, and the
    documents answer it."""

    _ingest(SYLLABUS.read_bytes(), PDF)
    monkeypatch.setattr(config, "INTERNAL_API_KEY", INTERNAL_KEY)

    def fake_reply(**kwargs):
        return "It states the midterm exam, the final exam and the project."

    monkeypatch.setattr(main, "generate_chat_reply", fake_reply)

    async def no_tasks(**kwargs):
        return {"tasks": [], "total": 0}

    monkeypatch.setattr(
        "app.agents.chat_orchestrator.list_student_tasks", no_tasks
    )

    response = TestClient(main.app).post(
        "/internal/v1/chat",
        headers=HEADERS,
        json={
            **CHAT_BODY,
            "message": "What tasks are in this syllabus?",
            "document_ids": [DOCUMENT_ID],
        },
    )

    assert response.status_code == 200
    body = response.json()

    assert "midterm exam" in body["content"].lower()
    # It is answered from the syllabus, not proposed as a new task.
    assert body["proposals"] == []
    assert body["citations"]


# --- tasks out of a document -----------------------------------------------


def _document_answer(monkeypatch, **overrides):
    import json as json_module

    payload = {
        "proposals": [
            {
                "title": "Networking Midterm Exam",
                "category": "Exam",
                "priority": "high",
                "deadline_words": "Week 7",
                "evidence": VERBATIM_EVIDENCE,
            },
            {
                "title": "Database Project",
                "category": "Project",
                "evidence": HALLUCINATED_EVIDENCE,
            },
        ]
    }
    payload.update(overrides)
    return json_module.dumps(payload)


def test_extract_tasks_from_the_fixture(chroma, monkeypatch):
    _ingest(SYLLABUS.read_bytes(), PDF)
    _fake_ollama(monkeypatch, _document_answer(monkeypatch))

    response = TestClient(main.app).post(
        "/internal/v1/extract-tasks",
        headers=HEADERS,
        json={
            "student_id": STUDENT_ID,
            "document_id": DOCUMENT_ID,
            "timezone": ZONE,
            "current_time_utc": TIME,
        },
    )

    assert response.status_code == 200
    proposals = response.json()["proposals"]

    titles = [proposal["title"] for proposal in proposals]
    assert "Networking Midterm Exam" in titles
    assert "Database Project" in titles

    # The verbatim quote survives; the made-up one does not.
    by_title = {proposal["title"]: proposal for proposal in proposals}
    assert by_title["Networking Midterm Exam"]["evidence"] == (
        VERBATIM_EVIDENCE
    )
    assert by_title["Database Project"]["evidence"] is None

    # "Week 7" is in the document but is not a date, so the deadline is
    # empty and the student is told rather than guessing.
    assert by_title["Networking Midterm Exam"]["due_date"] is None
    assert "Networking Midterm Exam" in response.json()["warnings"][0]


def test_a_document_without_chunks_says_so(monkeypatch, chroma):
    monkeypatch.setattr(config, "INTERNAL_API_KEY", INTERNAL_KEY)

    def no_model(**kwargs):
        raise AssertionError("Ollama must not be called for an unknown document")

    monkeypatch.setattr(task_extraction, "Client", no_model)

    response = TestClient(main.app).post(
        "/internal/v1/extract-tasks",
        headers=HEADERS,
        json={
            "student_id": STUDENT_ID,
            "document_id": DOCUMENT_ID,
            "timezone": ZONE,
            "current_time_utc": TIME,
        },
    )

    assert response.status_code == 200
    assert response.json() == {
        "proposals": [],
        "warnings": [qa.NO_CONTENT_WARNING],
    }


def test_extract_tasks_from_text_still_works(monkeypatch, chroma):
    monkeypatch.setattr(config, "INTERNAL_API_KEY", INTERNAL_KEY)
    _fake_ollama(
        monkeypatch,
        '{"proposals": [{"title": "Database Project", '
        '"category": "Project"}]}',
    )

    response = TestClient(main.app).post(
        "/internal/v1/extract-tasks",
        headers=HEADERS,
        json={
            "student_id": STUDENT_ID,
            "message": "I have a Database project due tomorrow.",
            "timezone": ZONE,
            "current_time_utc": TIME,
        },
    )

    assert response.status_code == 200
    assert response.json()["proposals"][0]["title"] == "Database Project"
    # A message is not a document, so there is no evidence quote.
    assert response.json()["proposals"][0]["evidence"] is None


def test_extract_tasks_rejects_a_bad_document_id(monkeypatch, chroma):
    monkeypatch.setattr(config, "INTERNAL_API_KEY", INTERNAL_KEY)

    response = TestClient(main.app).post(
        "/internal/v1/extract-tasks",
        headers=HEADERS,
        json={
            "student_id": STUDENT_ID,
            "document_id": "not-a-uuid",
            "timezone": ZONE,
            "current_time_utc": TIME,
        },
    )

    assert response.status_code == 422


def test_extract_tasks_requires_a_source(monkeypatch, chroma):
    monkeypatch.setattr(config, "INTERNAL_API_KEY", INTERNAL_KEY)

    response = TestClient(main.app).post(
        "/internal/v1/extract-tasks",
        headers=HEADERS,
        json={
            "student_id": STUDENT_ID,
            "timezone": ZONE,
            "current_time_utc": TIME,
        },
    )

    assert response.status_code == 422


def test_another_students_document_is_not_extracted(monkeypatch, chroma):
    """The student is taken from the header, so their name is not needed."""

    _ingest(SYLLABUS.read_bytes(), PDF, student_id=OTHER_STUDENT_ID)

    def no_model(**kwargs):
        raise AssertionError("Ollama must not be called")

    monkeypatch.setattr(task_extraction, "Client", no_model)

    response = TestClient(main.app).post(
        "/internal/v1/extract-tasks",
        headers=HEADERS,
        json={
            "student_id": STUDENT_ID,
            "document_id": DOCUMENT_ID,
            "timezone": ZONE,
            "current_time_utc": TIME,
        },
    )

    assert response.status_code == 200
    assert response.json()["warnings"] == [qa.NO_CONTENT_WARNING]


# --- the live path ---------------------------------------------------------


def _embedding_model_available() -> bool:
    import httpx

    try:
        response = httpx.get(
            f"{config.OLLAMA_BASE_URL}/api/tags", timeout=5
        )
        models = {
            model.get("name") for model in response.json().get("models", [])
        }
    except Exception:
        return False

    return bool(
        {config.EMBEDDING_MODEL, f"{config.EMBEDDING_MODEL}:latest"} & models
    )


@pytest.mark.ollama
@pytest.mark.skipif(
    not _embedding_model_available(),
    reason="nomic-embed-text is not pulled in Ollama",
)
def test_live_ask_and_extract_from_the_syllabus(chroma, monkeypatch):
    """Ingest the real fixture, ask about it, read its tasks, delete it."""

    monkeypatch.setattr(config, "INTERNAL_API_KEY", INTERNAL_KEY)
    monkeypatch.setattr(config, "EMBEDDING_TIMEOUT_SECONDS", 300.0)
    monkeypatch.setattr(qa, "DOCUMENT_EXTRACT_TIMEOUT_SECONDS", 300.0)

    client = TestClient(main.app)

    posted = client.post(
        "/internal/v1/documents",
        headers=HEADERS,
        data={
            "document_id": DOCUMENT_ID,
            "filename": "syllabus.pdf",
            "content_type": PDF,
        },
        files={"file": ("syllabus.pdf", SYLLABUS.read_bytes(), PDF)},
    )
    assert posted.status_code == 200
    assert posted.json()["page_count"] == 2

    asked = client.post(
        "/internal/v1/ask",
        headers=HEADERS,
        json={
            "student_id": STUDENT_ID,
            "question": SYLLABUS_QUESTION,
            "document_ids": [DOCUMENT_ID],
            "timezone": ZONE,
            "current_time_utc": TIME,
        },
    )

    assert asked.status_code == 200
    body = asked.json()
    assert body["status"] == "answered"
    assert "30" in body["answer"]

    citation = body["citations"][0]
    assert citation["document_id"] == DOCUMENT_ID
    assert citation["filename"] == "syllabus.pdf"
    assert citation["page"] == 1
    assert "30%" in citation["excerpt"]

    extracted = client.post(
        "/internal/v1/extract-tasks",
        headers=HEADERS,
        json={
            "student_id": STUDENT_ID,
            "document_id": DOCUMENT_ID,
            "timezone": ZONE,
            "current_time_utc": TIME,
        },
    )

    assert extracted.status_code == 200
    proposals = extracted.json()["proposals"]
    assert proposals
    assert all(
        proposal["evidence"] is None or "Midterm" in proposal["evidence"]
        or len(proposal["evidence"]) <= 240
        for proposal in proposals
    )

    deleted = client.delete(
        f"/internal/v1/documents/{DOCUMENT_ID}", headers=HEADERS
    )

    assert deleted.status_code == 204
    assert store.count_document_chunks(STUDENT_ID, DOCUMENT_ID) == 0


# --- time limits: ask and chat end before the backend's 75 seconds ----------


def _chunk():
    return retriever.RetrievedChunk(
        chunk_id=f"{STUDENT_ID}:{DOCUMENT_ID}:0",
        document_id=DOCUMENT_ID,
        filename="syllabus.pdf",
        page=1,
        location="page 1",
        text="Midterm Exam: 30% of the final grade.",
        distance=0.1,
    )


def test_a_query_embedding_waits_at_most_its_own_limit(monkeypatch):
    timeouts = []

    def fake_embed(texts, timeout=None):
        timeouts.append(timeout)
        return [VECTOR]

    monkeypatch.setattr(retriever, "embed_texts", fake_embed)
    monkeypatch.setattr(retriever, "query_document_chunks", lambda **_: [])

    retriever.retrieve_relevant_chunks(STUDENT_ID, "question")
    retriever.retrieve_relevant_chunks(STUDENT_ID, "question", timeout=65.0)
    retriever.retrieve_relevant_chunks(STUDENT_ID, "question", timeout=5.0)
    # Never zero: the client would read it as "use the default".
    retriever.retrieve_relevant_chunks(STUDENT_ID, "question", timeout=0.0)

    limit = config.QUERY_EMBEDDING_TIMEOUT_SECONDS
    assert timeouts == [limit, limit, 5.0, 1.0]
    assert limit < config.EMBEDDING_TIMEOUT_SECONDS


def test_ask_shares_one_budget_between_search_and_answer(monkeypatch):
    monkeypatch.setattr(config, "INTERNAL_API_KEY", INTERNAL_KEY)
    searched = {}

    def fake_retrieve(**kwargs):
        searched.update(kwargs)
        return [_chunk()]

    monkeypatch.setattr(qa, "retrieve_relevant_chunks", fake_retrieve)
    captured = _fake_ollama(
        monkeypatch, _answer_form("The midterm exam is 30% of the grade.")
    )

    response = _ask(document_ids=[DOCUMENT_ID])

    assert response.status_code == 200
    assert searched["timeout"] == config.ASK_TIME_BUDGET_SECONDS
    assert captured["timeout"] <= config.OLLAMA_TIMEOUT_SECONDS
    assert captured["timeout"] <= config.ASK_TIME_BUDGET_SECONDS
    assert config.ASK_TIME_BUDGET_SECONDS < 75


def test_ask_is_a_503_when_the_search_used_up_the_budget(monkeypatch):
    monkeypatch.setattr(config, "INTERNAL_API_KEY", INTERNAL_KEY)
    monkeypatch.setattr(config, "ASK_TIME_BUDGET_SECONDS", 0.6)
    monkeypatch.setattr(config, "CHAT_REPLY_MIN_SECONDS", 0.5)

    def slow_retrieve(**kwargs):
        time.sleep(0.2)
        return [_chunk()]

    def unexpected_client(*args, **kwargs):
        raise AssertionError("no model call without time for it")

    monkeypatch.setattr(qa, "retrieve_relevant_chunks", slow_retrieve)
    monkeypatch.setattr(task_extraction, "Client", unexpected_client)

    response = _ask(document_ids=[DOCUMENT_ID])

    assert response.status_code == 503
    assert response.json() == {"detail": AI_UNAVAILABLE}


def test_chat_search_comes_out_of_the_chat_budget(chroma, monkeypatch):
    searched = {}

    def fake_retrieve(**kwargs):
        searched.update(kwargs)
        return [_chunk()]

    monkeypatch.setattr(workflow, "retrieve_relevant_chunks", fake_retrieve)

    response, captured = _chat(chroma, monkeypatch, document_ids=[DOCUMENT_ID])

    assert response.status_code == 200
    # The search leaves at least the reply's minimum for the reply.
    assert searched["timeout"] <= (
        config.CHAT_TIME_BUDGET_SECONDS - config.CHAT_REPLY_MIN_SECONDS
    )
    assert captured["timeout"] <= config.OLLAMA_TIMEOUT_SECONDS


def test_chat_skips_the_reply_when_the_search_used_up_the_budget(
    chroma, monkeypatch
):
    monkeypatch.setattr(config, "CHAT_TIME_BUDGET_SECONDS", 0.6)
    monkeypatch.setattr(config, "CHAT_REPLY_MIN_SECONDS", 0.5)

    def slow_retrieve(**kwargs):
        time.sleep(0.2)
        return [_chunk()]

    monkeypatch.setattr(workflow, "retrieve_relevant_chunks", slow_retrieve)

    response, captured = _chat(chroma, monkeypatch, document_ids=[DOCUMENT_ID])

    assert response.status_code == 200
    assert response.json()["content"] == workflow.NO_TIME_FOR_REPLY
    assert response.json()["citations"] == []
    assert not captured


# --- "not found" answers from the live model --------------------------------


@pytest.mark.parametrize(
    "answer",
    [
        # Seen with qwen2.5:3b on the sample syllabus (2026-11-29).
        "The excerpts do not provide the instructor's office phone number.",
        "The documents don't specify a room for the exam.",
        "I couldn’t find the exam room in your documents.",
        "The syllabus does not list the office hours.",
        "This information is not provided in the excerpts.",
        "The excerpts don't give a date for the final exam.",
    ],
)
def test_more_ways_of_saying_not_found(answer):
    assert qa.admits_absent(answer)


@pytest.mark.parametrize(
    "answer",
    [
        "The midterm exam does not cover chapters 4 to 7.",
        "The course does not have a lab exam; lab reports are 10%.",
        "The midterm exam is 30% of the final grade.",
    ],
)
def test_an_answer_about_what_is_not_there_is_still_an_answer(answer):
    assert not qa.admits_absent(answer)


def test_ask_shows_the_app_text_when_the_model_finds_nothing(chroma, monkeypatch):
    _ingest(SYLLABUS.read_bytes(), PDF)
    _fake_ollama(
        monkeypatch,
        _answer_form(
            "The excerpts do not provide the instructor's office phone number.",
            quote="",
        ),
    )

    response = _ask(
        question="What is the instructor's office phone number?",
        document_ids=[DOCUMENT_ID],
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "insufficient_evidence"
    assert body["citations"] == []
    # Not the model's "excerpts" sentence: the prompt's word stays inside.
    assert body["answer"] == qa.ABSTENTION


# --- an answer counts only with a quote from the documents ------------------


def _ask_with_form(monkeypatch, question, answer, quote):
    _ingest(SYLLABUS.read_bytes(), PDF)
    _fake_ollama(monkeypatch, _answer_form(answer, quote=quote))

    return _ask(question=question, document_ids=[DOCUMENT_ID]).json()


def test_related_facts_without_a_quote_are_not_an_answer(chroma, monkeypatch):
    # Seen with qwen2.5:3b on the sample syllabus (2026-11-29), before the
    # answer form: the final's weight given as where it is held.
    body = _ask_with_form(
        monkeypatch,
        "Where is the final exam held?",
        "The final exam covers all chapters and is 40% of the final grade.",
        quote="",
    )

    assert body["status"] == "insufficient_evidence"
    assert body["answer"] == qa.ABSTENTION
    assert body["citations"] == []


def test_a_quote_the_documents_do_not_hold_is_not_an_answer(
    chroma, monkeypatch
):
    body = _ask_with_form(
        monkeypatch,
        "Where is the final exam held?",
        "The final exam is held in room A101.",
        quote="The final exam is held in room A101.",
    )

    assert body["status"] == "insufficient_evidence"
    assert body["citations"] == []


def test_a_related_quote_with_a_not_stated_answer_is_not_an_answer(
    chroma, monkeypatch
):
    # Seen live: the weight line quoted, and the answer saying so itself.
    body = _ask_with_form(
        monkeypatch,
        "What is the date of the final exam?",
        "The date of the final exam is not specified in the syllabus.",
        quote="Final Exam: 40% of the final grade, covering all chapters.",
    )

    assert body["status"] == "insufficient_evidence"
    assert body["answer"] == qa.ABSTENTION


def test_a_no_answer_with_its_quote_is_an_answer(chroma, monkeypatch):
    # `admits_absent` took "do not include" for "not found" (3 in 5 live).
    body = _ask_with_form(
        monkeypatch,
        "Does the midterm cover chapter 5?",
        "The midterm covers Chapters 1 to 3, which do not include Chapter 5.",
        quote="It covers Chapters 1 to 3",
    )

    assert body["status"] == "answered"
    assert "Chapter 5" in body["answer"]
    assert body["citations"]


def test_a_later_sentence_about_a_missing_detail_keeps_the_answer(
    chroma, monkeypatch
):
    body = _ask_with_form(
        monkeypatch,
        "When is the midterm exam?",
        "The midterm exam is in week 7. Its start time is not given.",
        quote="Week 7: Midterm Exam in the lecture slot",
    )

    assert body["status"] == "answered"


def test_a_tidied_quote_still_counts(chroma, monkeypatch):
    # Seen live: "Weeks 8-12" for the document's "Week 8-12".
    body = _ask_with_form(
        monkeypatch,
        "Which chapters are taught in weeks 8 to 12?",
        "Chapters 4, 5 and 6 are taught in weeks 8 to 12.",
        quote="Weeks 8-12: Chapters 4, 5 and 6, project work begins.",
    )

    assert body["status"] == "answered"


@pytest.mark.parametrize(
    "content",
    [
        "The midterm exam is 30% of the final grade.",
        '{"asked_for": "the midterm weight", "quote": "Midterm Exam: 30%',
        "{}",
    ],
)
def test_an_answer_that_is_not_the_form_is_not_shown(
    chroma, monkeypatch, content
):
    _ingest(SYLLABUS.read_bytes(), PDF)
    _fake_ollama(monkeypatch, content)

    body = _ask(document_ids=[DOCUMENT_ID]).json()

    assert body["status"] == "insufficient_evidence"
    assert body["answer"] == qa.EMPTY_ANSWER
    assert body["citations"] == []


def test_every_field_of_the_answer_form_is_required():
    # With an optional field qwen2.5:3b wrote an empty `{}` (seen live).
    schema = qa.ModelAnswer.model_json_schema()

    assert set(schema["required"]) == {"asked_for", "quote", "answer"}
    assert list(schema["properties"]) == ["asked_for", "quote", "answer"]


@pytest.mark.parametrize(
    ("quote", "expected"),
    [
        ("Midterm Exam: 30% of the final grade", True),
        ("midterm exam: 30%   of the FINAL grade", True),
        ("Weeks 8-12: Chapters 4, 5 and 6", True),
        ("Chapter 6: The transport layer, TCP and UDP", True),
        ("", False),
        ("30%", False),
        ("The final exam is held in room A101", False),
        # One changed number is enough: it is not what the document says.
        ("Midterm Exam: 35% of the final grade", False),
        ("Final Exam: 40% of the final grade, held in week 9", False),
    ],
)
def test_quote_in_excerpts(quote, expected):
    chunks = [
        retriever.RetrievedChunk(
            chunk_id=f"{STUDENT_ID}:{DOCUMENT_ID}:0",
            document_id=DOCUMENT_ID,
            filename="syllabus.pdf",
            page=1,
            location="page 1",
            text=(
                "Midterm Exam: 30% of the final grade, held in week 7. "
                "Final Exam: 40% of the final grade, covering all chapters. "
                "Week 8-12: Chapters 4, 5 and 6, project work begins. "
                "6. The transport layer, TCP and UDP"
            ),
            distance=0.1,
        )
    ]

    assert qa.quote_in_excerpts(quote, chunks) is expected


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("The date of the final exam is not specified in the syllabus.", True),
        ("The documents do not mention a room.", True),
        ("There is no information about the office hours.", True),
        ("The midterm covers Chapters 1 to 3, which do not include Chapter 5.",
         False),
        ("The final exam does not cover the lab sheets.", False),
        ("The midterm is in week 7. Its start time is not given.", False),
    ],
)
def test_says_not_stated(answer, expected):
    assert qa.says_not_stated(answer) is expected


# --- document task labels: checked in code, as for messages -----------------


def _extract_document(monkeypatch, proposals):
    _ingest(SYLLABUS.read_bytes(), PDF)
    captured = _fake_ollama(monkeypatch, json.dumps({"proposals": proposals}))

    response = TestClient(main.app).post(
        "/internal/v1/extract-tasks",
        headers=HEADERS,
        json={
            "student_id": STUDENT_ID,
            "document_id": DOCUMENT_ID,
            "timezone": ZONE,
            "current_time_utc": TIME,
        },
    )

    assert response.status_code == 200
    return {p["title"]: p for p in response.json()["proposals"]}, captured


def test_document_labels_follow_the_document_not_the_model(chroma, monkeypatch):
    # What qwen2.5:3b answered for the sample syllabus on 2026-11-29.
    by_title, _ = _extract_document(
        monkeypatch,
        [
            {"title": "Midterm Exam", "priority": "high",
             "deadline_words": "week 7", "time_words": "14:00"},
            {"title": "Final Exam", "priority": "high", "category": "Project"},
            {"title": "Programming Project", "priority": "medium"},
            {"title": "Lab Reports", "category": "Other"},
            {"title": "Final Project", "course": "Advanced Robotics"},
            {"title": "Reading", "course": "COMPUTER NETWORKS (CS 301)"},
        ],
    )

    # Nothing in the syllabus says urgent: the model's "high" is dropped.
    assert {p["priority"] for p in by_title.values()} == {"medium"}

    assert by_title["Midterm Exam"]["category"] == "Exam"
    assert by_title["Final Exam"]["category"] == "Exam"
    assert by_title["Programming Project"]["category"] == "Project"
    assert by_title["Lab Reports"]["category"] == "Assignment"
    # "final" alone is not an exam word.
    assert by_title["Final Project"]["category"] == "Project"

    # A course the document doesn't name is dropped; one it names stays.
    assert by_title["Final Project"]["course"] is None
    assert by_title["Reading"]["course"] == "COMPUTER NETWORKS (CS 301)"

    # "14:00" is not in the document, and "week 7" is not a date.
    assert by_title["Midterm Exam"]["due_at"] is None
    assert by_title["Midterm Exam"]["due_date"] is None


def test_the_documents_own_urgency_words_still_count():
    proposal = {"title": "Lab Reports", "category": None, "priority": "low"}

    qa._check_document_labels(
        proposal, "Lab Reports are urgent and due every Friday."
    )

    assert proposal["priority"] == "high"
    assert proposal["category"] == "Assignment"


def test_document_extraction_is_bounded(chroma, monkeypatch):
    """A run-on quote once kept qwen2.5:3b writing until the 300 s timeout."""

    _, captured = _extract_document(monkeypatch, [])

    assert captured["options"]["num_predict"] == qa.DOCUMENT_EXTRACT_MAX_TOKENS
    item = captured["format"]["$defs"]["ModelDocumentProposal"]["properties"]
    assert {"maxLength": qa.EVIDENCE_MAX, "type": "string"} in (
        item["evidence"]["anyOf"]
    )
    assert item["title"]["maxLength"] == 200
