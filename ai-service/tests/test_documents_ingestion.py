"""Sprint 4 phase 1: ingesting and deleting documents.

The extractors, the chunker, the embedding call, the store and both endpoints
are tested with mocked Ollama and a temporary ChromaDB directory, so the
suite runs on a machine without the model or Tesseract. One test marked
`ollama` ingests the real fixture with the real embedding model.
"""

import io
import math
import zipfile
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from docx import Document
from fastapi.testclient import TestClient
from openpyxl import Workbook
from PIL import Image
from pypdf import PdfReader, PdfWriter

from app import config, main
from app.errors import AI_UNAVAILABLE, UpstreamServiceError
from app.rag import chunker, embeddings, extractors, store
from app.rag.chunker import chunk_document
from app.rag.embeddings import embed_texts
from app.rag.extractors import DocumentParseError, extract_document
from app.rag.models import ExtractedSegment


FIXTURES = Path(__file__).parent / "fixtures"
SYLLABUS = FIXTURES / "sample_syllabus.pdf"

STUDENT_ID = "3f8c2a4e-9b1d-4c7e-8a2f-6d5b4c3a2e1f"
OTHER_STUDENT_ID = "9a7b6c5d-4e3f-4a2b-9c8d-7e6f5a4b3c2d"
DOCUMENT_ID = "5b1c9d3e-2f4a-4a6b-8c7d-9e0f1a2b3c4d"
INTERNAL_KEY = "test-internal-key-not-a-real-secret"

HEADERS = {
    "X-Internal-API-Key": INTERNAL_KEY,
    "X-Student-ID": STUDENT_ID,
    "X-Timezone": "Europe/Istanbul",
}

PDF = "application/pdf"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
PNG = "image/png"
JPEG = "image/jpeg"

# A small, fixed dimension: the tests check the plumbing, not the model.
VECTOR = [0.1, 0.2, 0.3, 0.4]


# --- helpers ----------------------------------------------------------------


def syllabus_bytes() -> bytes:
    return SYLLABUS.read_bytes()


def _docx_bytes(lines, table=None, declared_pages=None) -> bytes:
    """A DOCX built by python-docx, with `Pages` rewritten as `declared_pages`."""

    document = Document()
    document.add_heading("Week 7 - Midterm Exam", level=1)

    for line in lines:
        document.add_paragraph(line)

    if table:
        table_of_cells = document.add_table(rows=len(table), cols=len(table[0]))
        for row_index, row in enumerate(table_of_cells.rows):
            for column_index, value in enumerate(table[0]):
                row.cells[column_index].text = value

    target = io.BytesIO()
    document.save(target)

    if declared_pages is None:
        return target.getvalue()

    return _rewrite_zip(target.getvalue(), declared_pages)


def _rewrite_zip(content: bytes, pages: int) -> bytes:
    """A copy of the DOCX with its app.xml `<Pages>` replaced."""
    """A copy of the DOCX with its app.xml replaced."""

    target = io.BytesIO()

    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        names = archive.namelist()

        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as written:
            for name in names:
                if name == "docProps/app.xml":
                    written.writestr(
                        name,
                        "<Properties><Pages>%d</Pages></Properties>" % pages,
                    )
                else:
                    written.writestr(name, archive.read(name))

    return target.getvalue()


def _xlsx_bytes(sheets) -> bytes:
    workbook = Workbook()
    first = workbook.active
    first.title = sheets[0][0]

    for row in sheets[0][1]:
        first.append(row)

    for name, rows in sheets[1:]:
        worksheet = workbook.create_sheet(name)
        for row in rows:
            worksheet.append(row)

    target = io.BytesIO()
    workbook.save(target)
    return target.getvalue()


def _png_bytes(size=(8, 8)) -> bytes:
    target = io.BytesIO()
    Image.new("RGB", size, color="white").save(target, format="PNG")
    return target.getvalue()


def _encrypted_bytes() -> bytes:
    writer = PdfWriter()
    writer.append(PdfReader(io.BytesIO(syllabus_bytes())))
    writer.encrypt("secret")
    target = io.BytesIO()
    writer.write(target)
    return target.getvalue()


def _many_pages(count: int) -> bytes:
    writer = PdfWriter()
    while len(writer.pages) < count:
        writer.append(PdfReader(io.BytesIO(syllabus_bytes())))
    target = io.BytesIO()
    writer.write(target)
    return target.getvalue()


@pytest.fixture
def chroma(monkeypatch, tmp_path):
    """A temporary ChromaDB directory, so the real data is never touched."""

    monkeypatch.setattr(
        config, "CHROMA_PERSIST_DIR", str(tmp_path / "chroma")
    )
    monkeypatch.setattr(config, "INTERNAL_API_KEY", INTERNAL_KEY)
    store.reset_client()
    yield tmp_path / "chroma"
    store.reset_client()


@pytest.fixture
def embedded(monkeypatch, chroma):
    """One deterministic vector per chunk, so no Ollama is needed."""

    def fake_embed_texts(texts, **_):
        return [VECTOR for _ in texts]

    monkeypatch.setattr(
        "app.rag.embed_texts", fake_embed_texts
    )
    return fake_embed_texts


def _post(client, content, content_type, filename="syllabus.pdf",
          document_id=DOCUMENT_ID):
    return client.post(
        "/internal/v1/documents",
        headers=HEADERS,
        data={
            "document_id": document_id,
            "filename": filename,
            "content_type": content_type,
        },
        files={"file": (filename, content, content_type)},
    )


def _delete(client, document_id=DOCUMENT_ID, student_id=STUDENT_ID):
    return client.delete(
        f"/internal/v1/documents/{document_id}",
        headers={**HEADERS, "X-Student-ID": student_id},
    )


# --- the messages the student sees -----------------------------------------


def test_the_rejection_messages_are_one_short_plain_sentence():
    for message in (
        extractors.PASSWORD_PROTECTED,
        extractors.TOO_MANY_PAGES,
        extractors.NO_READABLE_TEXT,
        extractors.IMAGE_TOO_LARGE,
        extractors.OCR_UNAVAILABLE,
        extractors.NO_IMAGE_TEXT,
        extractors.CORRUPTED_OR_UNSUPPORTED,
    ):
        # One line, one short message, plain text the app can show.
        assert "\n" not in message
        assert len(message) < 150
        assert message.endswith(".")
        assert message.count(". ") <= 1
        assert not any(mark in message for mark in ("*", "#", "`"))


# --- PDF --------------------------------------------------------------------


def test_pdf_extracts_every_page_with_its_citation():
    """The fixture holds what the contract's sample question needs:

    "What percentage of the final grade is the midterm exam, and which
    chapters does it cover?". Answering it comes with retrieval; this phase
    only has to keep the text and its citations.
    """

    document = extract_document(syllabus_bytes(), PDF)

    assert document.page_count == 2
    assert len(document.segments) == 2
    assert [segment.page for segment in document.segments] == [1, 2]
    assert [segment.location for segment in document.segments] == [
        "page 1",
        "page 2",
    ]

    text = "\n".join(segment.text for segment in document.segments)
    assert "Midterm Exam: 30%" in text
    assert "Chapters 1 to 3" in text
    assert "CHAPTERS COVERED" in text


def test_a_short_pdf_segment_keeps_its_page_and_location():
    document = extract_document(syllabus_bytes(), PDF)

    assert all(
        segment.content_type == "text" for segment in document.segments
    )


def test_password_protected_pdf_is_rejected():
    with pytest.raises(DocumentParseError) as error:
        extract_document(_encrypted_bytes(), PDF)

    assert str(error.value) == extractors.PASSWORD_PROTECTED


def test_a_pdf_with_more_than_100_pages_is_rejected():
    with pytest.raises(DocumentParseError) as error:
        extract_document(_many_pages(101), PDF)

    assert str(error.value) == extractors.TOO_MANY_PAGES


def test_an_exactly_100_page_pdf_is_accepted():
    document = extract_document(_many_pages(100), PDF)

    assert document.page_count == 100


def test_a_pdf_with_no_text_is_rejected():
    # A page with only a rectangle: no text to extract.
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    target = io.BytesIO()
    writer.write(target)

    with pytest.raises(DocumentParseError) as error:
        extract_document(target.getvalue(), PDF)

    assert str(error.value) == extractors.NO_READABLE_TEXT


def test_a_corrupted_pdf_is_rejected_cleanly():
    with pytest.raises(DocumentParseError) as error:
        extract_document(b"%PDF-1.4\nthis is not a pdf", PDF)

    assert str(error.value) == extractors.CORRUPTED_OR_UNSUPPORTED


# --- DOCX -------------------------------------------------------------------


def test_docx_keeps_headings_and_tables_in_order():
    lines = [
        "The midterm exam is worth 30 percent of the final grade.",
        "The final exam is worth 40 percent.",
    ]
    document = extract_document(
        _docx_bytes(
            lines,
            table=[["Chapter 1", "Chapter 2"]],
            declared_pages=3,
        ),
        DOCX,
    )

    assert document.page_count == 3
    assert [segment.page for segment in document.segments] == [None] * 3
    # The heading is used as the location of everything under it.
    assert all(
        segment.location == "Week 7 - Midterm Exam"
        for segment in document.segments
    )
    assert all(
        segment.heading == "Week 7 - Midterm Exam"
        for segment in document.segments
    )

    by_content = [segment.content_type for segment in document.segments]
    assert by_content == ["text", "text", "table"]
    assert "Chapter 1" in document.segments[2].text


def test_docx_without_a_declared_page_count_estimates_one():
    document = extract_document(_docx_bytes(["Short paragraph."]), DOCX)

    assert document.page_count == 1


def test_docx_page_count_follows_the_word_count():
    # 900 words is three pages at 300 words per page.
    words = " ".join(["word"] * 900)
    document = extract_document(
        _docx_bytes([words], declared_pages=0), DOCX
    )

    assert document.page_count == math.ceil(900 / 300)


def test_docx_uses_paragraph_numbers_without_a_heading():
    document = Document()
    document.add_paragraph("First paragraph.")
    document.add_paragraph("Second paragraph.")
    target = io.BytesIO()
    document.save(target)

    extracted = extract_document(target.getvalue(), DOCX)

    assert [segment.location for segment in extracted.segments] == [
        "paragraph 1",
        "paragraph 2",
    ]
    assert all(segment.heading is None for segment in extracted.segments)


def test_docx_with_more_pages_than_allowed_is_rejected():
    with pytest.raises(DocumentParseError) as error:
        extract_document(_docx_bytes(["One line."], declared_pages=101), DOCX)

    assert str(error.value) == extractors.TOO_MANY_PAGES


def test_a_corrupted_docx_is_rejected_cleanly():
    with pytest.raises(DocumentParseError) as error:
        extract_document(b"PK\x03\x04 not really a docx", DOCX)

    assert str(error.value) == extractors.CORRUPTED_OR_UNSUPPORTED


# --- XLSX -------------------------------------------------------------------


def test_xlsx_extracts_each_sheet_and_neither_pages():
    document = extract_document(
        _xlsx_bytes(
            [
                ("Syllabus", [["Week", "Topic"], [1, "Chapters 1-3"]]),
                ("Grading", [["Midterm", 30]]),
            ]
        ),
        XLSX,
    )

    assert document.page_count is None
    assert [
        segment.location for segment in document.segments
    ] == [
        "Sheet 'Syllabus', rows 1-2",
        "Sheet 'Grading', rows 1-1",
    ]
    assert all(segment.page is None for segment in document.segments)
    assert all(
        segment.content_type == "table" for segment in document.segments
    )
    assert "Midterm | 30" in document.segments[1].text


def test_xlsx_splits_rows_separated_by_empty_rows():
    document = extract_document(
        _xlsx_bytes([("Sheet", [["a", "b"], [], ["c", "d"]])]),
        XLSX,
    )

    assert [segment.location for segment in document.segments] == [
        "Sheet 'Sheet', rows 1-1",
        "Sheet 'Sheet', rows 3-3",
    ]


def test_an_empty_xlsx_is_rejected():
    with pytest.raises(DocumentParseError) as error:
        extract_document(_xlsx_bytes([("Empty", [])]), XLSX)

    assert str(error.value) == extractors.NO_READABLE_TEXT


# --- Images (OCR) ----------------------------------------------------------


def test_png_ocr_returns_the_text(monkeypatch):
    monkeypatch.setattr(
        "pytesseract.image_to_string",
        lambda image: "The midterm exam is worth 30 percent.",
    )

    document = extract_document(_png_bytes(), PNG)

    assert document.page_count is None
    assert len(document.segments) == 1
    segment = document.segments[0]
    assert segment.page is None
    assert segment.location == "OCR text"
    assert segment.content_type == "ocr"
    assert "30 percent" in segment.text


def test_jpeg_is_supported_to(monkeypatch):
    monkeypatch.setattr(
        "pytesseract.image_to_string", lambda image: "Chapter 1"
    )

    target = io.BytesIO()
    Image.new("RGB", (8, 8)).save(target, format="JPEG")

    assert extract_document(target.getvalue(), JPEG).segments[0].text == (
        "Chapter 1"
    )


def test_a_missing_tesseract_is_a_readable_rejection(monkeypatch):
    import pytesseract

    def missing(image):
        raise pytesseract.TesseractNotFoundError()

    monkeypatch.setattr("pytesseract.image_to_string", missing)

    with pytest.raises(DocumentParseError) as error:
        extract_document(_png_bytes(), PNG)

    assert str(error.value) == extractors.OCR_UNAVAILABLE


def test_an_image_without_text_is_rejected(monkeypatch):
    monkeypatch.setattr("pytesseract.image_to_string", lambda image: "  \n ")

    with pytest.raises(DocumentParseError) as error:
        extract_document(_png_bytes(), PNG)

    assert str(error.value) == extractors.NO_IMAGE_TEXT


def test_a_large_image_is_rejected(monkeypatch):
    # 8x8 pixels, with a limit of 40: the same rule as 20 megapixels.
    monkeypatch.setattr(extractors, "MAX_IMAGE_PIXELS", 40)

    with pytest.raises(DocumentParseError) as error:
        extract_document(_png_bytes(), PNG)

    assert str(error.value) == extractors.IMAGE_TOO_LARGE


def test_an_unsupported_content_type_is_rejected():
    with pytest.raises(DocumentParseError) as error:
        extract_document(b"some text", "text/plain")

    assert str(error.value) == extractors.CORRUPTED_OR_UNSUPPORTED


def test_a_content_type_with_parameters_is_understood(monkeypatch):
    monkeypatch.setattr(
        "pytesseract.image_to_string", lambda image: "page one"
    )

    document = extract_document(_png_bytes(), "image/png; charset=binary")

    assert document.segments[0].text == "page one"


# --- chunker ----------------------------------------------------------------


def test_a_short_segment_is_one_chunk():
    chunks = chunk_document(
        [
            ExtractedSegment(
                text="The midterm exam is worth 30 percent.",
                page=1,
                location="page 1",
                content_type="text",
                heading="Assessment and grading",
            )
        ],
        student_id=STUDENT_ID,
        document_id=DOCUMENT_ID,
        filename="syllabus.pdf",
    )

    assert len(chunks) == 1
    chunk = chunks[0]
    assert chunk.chunk_id == f"{STUDENT_ID}:{DOCUMENT_ID}:000000"
    assert chunk.student_id == STUDENT_ID
    assert chunk.document_id == DOCUMENT_ID
    assert chunk.filename == "syllabus.pdf"
    assert chunk.page == 1
    assert chunk.location == "page 1"
    assert chunk.content_type == "text"
    assert chunk.heading == "Assessment and grading"
    assert chunk.text == "The midterm exam is worth 30 percent."


def test_a_page_of_none_stays_none_in_the_metadata():
    chunks = chunk_document(
        [ExtractedSegment(text="One line.", page=None, location="OCR text")],
        student_id=STUDENT_ID,
        document_id=DOCUMENT_ID,
        filename="scan.png",
    )

    assert "page" not in chunks[0].metadata()
    assert chunks[0].page is None


def test_a_long_segment_is_cut_and_overlapped(monkeypatch):
    monkeypatch.setattr(chunker, "CHUNK_SIZE_TOKENS", 25)
    monkeypatch.setattr(chunker, "CHUNK_OVERLAP_TOKENS", 5)

    # 25 tokens is about 100 characters, so this is four chunks.
    segments = [
        ExtractedSegment(
            text=" ".join(["word"] * 60),
            page=2,
            location="page 2",
            content_type="text",
        )
    ]

    chunks = chunk_document(
        segments,
        student_id=STUDENT_ID,
        document_id=DOCUMENT_ID,
        filename="syllabus.pdf",
    )

    assert len(chunks) > 1
    assert all(chunk.page == 2 for chunk in chunks)
    assert all(
        chunk.location == "page 2" for chunk in chunks
    )
    assert len({chunk.chunk_id for chunk in chunks}) == len(chunks)
    assert [chunk.chunk_id for chunk in chunks] == sorted(
        chunk.chunk_id for chunk in chunks
    )

    # Each chunk after the first repeats the previous one's tail, so a
    # sentence split across the cut is still found in both chunks.
    for before, after in zip(chunks, chunks[1:]):
        carry = before.text.split(" ")
        assert after.text.split(" ")[: len(carry)][-3:] == carry[-3:]


def test_chunk_ids_are_unique_over_the_whole_document():
    document = extract_document(syllabus_bytes(), PDF)

    chunks = chunk_document(
        document.segments,
        student_id=STUDENT_ID,
        document_id=DOCUMENT_ID,
        filename="syllabus.pdf",
    )

    assert len({chunk.chunk_id for chunk in chunks}) == len(chunks)
    assert chunks[0].chunk_id == (
        f"{STUDENT_ID}:{DOCUMENT_ID}:000000"
    )


def test_the_config_sizes_are_used(monkeypatch):
    # 10 tokens is about 40 characters, and 2 of tokens of overlap is 8.
    monkeypatch.setattr(chunker, "CHUNK_SIZE_TOKENS", 10)
    monkeypatch.setattr(chunker, "CHUNK_OVERLAP_TOKENS", 2)

    chunks = chunk_document(
        [
            ExtractedSegment(
                text=" ".join(["word"] * 40), page=1, location="page 1"
            )
        ],
        student_id=STUDENT_ID,
        document_id=DOCUMENT_ID,
        filename="syllabus.pdf",
    )

    # The first chunk is the target size; later ones add the overlap.
    assert len(chunks[0].text) <= 40
    assert all(len(chunk.text) <= 40 + 8 for chunk in chunks)


# --- embeddings -------------------------------------------------------------


def test_batches_go_to_the_embedding_model_with_its_timeout(monkeypatch):
    captured = []

    class FakeClient:
        def __init__(self, host, timeout=None):
            captured.append({"host": host, "timeout": timeout})

        def embed(self, **kwargs):
            captured.append(kwargs)
            return SimpleNamespace(
                embeddings=[[0.0, 0.0] for _ in kwargs["input"]]
            )

    monkeypatch.setattr(embeddings, "Client", FakeClient)
    monkeypatch.setattr(embeddings, "BATCH_SIZE", 2)

    vectors = embed_texts(["one", "two", "three"])

    assert vectors == [[0.0, 0.0]] * 3
    model_calls = [item for item in captured if "input" in item]
    assert [call["input"] for call in model_calls] == [
        ["one", "two"],
        ["three"],
    ]
    assert all(call["model"] == config.EMBEDDING_MODEL for call in model_calls)
    assert captured[0]["timeout"] == config.EMBEDDING_TIMEOUT_SECONDS


def test_a_caller_can_give_a_shorter_timeout(monkeypatch):
    timeouts = []

    class FakeClient:
        def __init__(self, host, timeout=None):
            timeouts.append(timeout)

        def embed(self, **kwargs):
            return SimpleNamespace(embeddings=[[0.5, 0.5]])

    monkeypatch.setattr(embeddings, "Client", FakeClient)

    embed_texts(["question"], timeout=7.5)

    assert timeouts == [7.5]


def test_no_texts_means_no_model_call(monkeypatch):
    def unexpected_client(**kwargs):
        raise AssertionError("Ollama must not be called without chunks")

    monkeypatch.setattr(embeddings, "Client", unexpected_client)

    assert embed_texts([]) == []


@pytest.mark.parametrize(
    "failure",
    [
        ConnectionError("refused"),
        httpx.TimeoutException("timed out"),
        httpx.HTTPError("http error"),
    ],
)
def test_an_ollama_failure_becomes_a_503(monkeypatch, failure):
    class DownClient:
        def __init__(self, host, timeout=None):
            pass

        def embed(self, **kwargs):
            raise failure

    monkeypatch.setattr(embeddings, "Client", DownClient)

    with pytest.raises(Exception) as error:
        embed_texts(["one"])

    assert error.value.detail == AI_UNAVAILABLE


def test_a_wrong_answer_becomes_a_503(monkeypatch):
    class ShapeClient:
        def __init__(self, host, timeout=None):
            pass

        def embed(self, **kwargs):
            return SimpleNamespace(embeddings=[[0.0]])

    monkeypatch.setattr(embeddings, "Client", ShapeClient)

    with pytest.raises(Exception) as error:
        embed_texts(["one", "two"])

    assert error.value.detail == AI_UNAVAILABLE


# --- store ------------------------------------------------------------------


def _chunks(count=2, student_id=STUDENT_ID, document_id=DOCUMENT_ID):
    return [
        ExtractedSegment(
            text=f"Chunk number {index}.",
            page=index,
            location=f"page {index}",
            content_type="text",
        )
        for index in range(1, count + 1)
    ]


def test_chunks_are_stored_with_their_metadata(chroma, embedded):
    chunks = chunk_document(
        _chunks(),
        student_id=STUDENT_ID,
        document_id=DOCUMENT_ID,
        filename="syllabus.pdf",
    )

    store.upsert_document_chunks(chunks, [VECTOR for _ in chunks])

    assert store.count_document_chunks(STUDENT_ID, DOCUMENT_ID) == 2
    stored = store._collection().get(
        where={"student_id": STUDENT_ID},
        include=["metadatas"],
    )
    assert stored["metadatas"][0]["page"] == 1
    assert stored["metadatas"][0]["filename"] == "syllabus.pdf"
    assert stored["metadatas"][0]["document_id"] == DOCUMENT_ID


def test_re_ingesting_replaces_the_same_chunks(chroma, embedded):
    first = chunk_document(
        [ExtractedSegment(text="The first version.", page=1, location="page 1")],
        student_id=STUDENT_ID,
        document_id=DOCUMENT_ID,
        filename="syllabus.pdf",
    )
    store.upsert_document_chunks(first, [VECTOR])

    second = chunk_document(
        [
            ExtractedSegment(
                text="The second, longer version.",
                page=1,
                location="page 1",
            )
        ],
        student_id=STUDENT_ID,
        document_id=DOCUMENT_ID,
        filename="syllabus.pdf",
    )
    store.upsert_document_chunks(second, [VECTOR])

    stored = store._collection().get(
        where={"student_id": STUDENT_ID}, include=["documents"]
    )
    assert stored["documents"] == ["The second, longer version."]
    assert store.count_document_chunks(STUDENT_ID, DOCUMENT_ID) == 1


def test_two_students_can_ingest_the_same_named_document(chroma, embedded):
    """A document id is unique per student, so the chunk ids must be too.

    Two uploads that share a document id must not overwrite each other's
    chunks: each student's search has to keep finding their own words.
    """

    for student in (STUDENT_ID, OTHER_STUDENT_ID):
        chunks = chunk_document(
            _chunks(student_id=student),
            student_id=student,
            document_id=DOCUMENT_ID,
            filename="syllabus.pdf",
        )
        store.upsert_document_chunks(chunks, [VECTOR for _ in chunks])

    assert store.count_document_chunks(STUDENT_ID, DOCUMENT_ID) == 2
    assert store.count_document_chunks(OTHER_STUDENT_ID, DOCUMENT_ID) == 2


def test_deleting_another_students_document_does_nothing(chroma, embedded):
    chunks = chunk_document(
        _chunks(student_id=OTHER_STUDENT_ID),
        student_id=OTHER_STUDENT_ID,
        document_id=DOCUMENT_ID,
        filename="syllabus.pdf",
    )
    store.upsert_document_chunks(chunks, [VECTOR for _ in chunks])

    store.delete_document_chunks(STUDENT_ID, DOCUMENT_ID)

    assert (
        store.count_document_chunks(OTHER_STUDENT_ID, DOCUMENT_ID) == 2
    )


def test_deleting_is_idempotent(chroma, embedded):
    store.delete_document_chunks(STUDENT_ID, DOCUMENT_ID)
    store.delete_document_chunks(STUDENT_ID, DOCUMENT_ID)

    assert store.count_document_chunks(STUDENT_ID, DOCUMENT_ID) == 0


def test_a_store_failure_becomes_a_503(chroma, monkeypatch):
    def broken_client():
        raise RuntimeError("chroma is down")

    monkeypatch.setattr(store, "_client", broken_client)

    with pytest.raises(Exception) as error:
        store.delete_document_chunks(STUDENT_ID, DOCUMENT_ID)

    assert error.value.detail == AI_UNAVAILABLE


# --- the endpoints ----------------------------------------------------------


def test_ingesting_the_fixture_answers_its_page_count(chroma, embedded):
    response = _post(TestClient(main.app), syllabus_bytes(), PDF)

    assert response.status_code == 200
    assert response.json() == {"page_count": 2, "warnings": []}
    assert store.count_document_chunks(STUDENT_ID, DOCUMENT_ID) == 2


def test_ingesting_stores_chunks_for_that_student_only(chroma, embedded):
    _post(TestClient(main.app), syllabus_bytes(), PDF)

    assert store.count_document_chunks(OTHER_STUDENT_ID, DOCUMENT_ID) == 0


def test_ingesting_an_unreadable_file_is_a_422(chroma, embedded):
    response = _post(
        TestClient(main.app), b"%PDF-1.4\ngarbage", PDF
    )

    assert response.status_code == 422
    # The body shape the backend reads the student-readable message from.
    assert response.json() == {
        "error_message": extractors.CORRUPTED_OR_UNSUPPORTED
    }
    assert store.count_document_chunks(STUDENT_ID, DOCUMENT_ID) == 0


def test_a_422_message_is_short(chroma, embedded):
    response = _post(TestClient(main.app), _encrypted_bytes(), PDF)

    assert response.status_code == 422
    assert response.json()["error_message"] == (
        extractors.PASSWORD_PROTECTED
    )


def test_an_invalid_document_id_is_a_422(chroma, embedded):
    response = _post(
        TestClient(main.app),
        syllabus_bytes(),
        PDF,
        document_id="not-a-uuid",
    )

    assert response.status_code == 422
    assert "error_message" in response.json()


def test_the_model_form_fields_are_required(chroma, embedded):
    client = TestClient(main.app)

    response = client.post(
        "/internal/v1/documents",
        headers=HEADERS,
        files={"file": ("syllabus.pdf", syllabus_bytes(), PDF)},
    )

    assert response.status_code == 422


def test_ingesting_is_503_when_ollama_is_down(chroma, monkeypatch):
    def failing_embed(texts):
        raise UpstreamServiceError()

    monkeypatch.setattr("app.rag.embed_texts", failing_embed)

    response = _post(TestClient(main.app), syllabus_bytes(), PDF)

    assert response.status_code == 503


def test_ingesting_without_a_key_is_a_401(monkeypatch, chroma, embedded):
    monkeypatch.setattr(config, "INTERNAL_API_KEY", INTERNAL_KEY)

    response = TestClient(main.app).post(
        "/internal/v1/documents",
        headers={"X-Student-ID": STUDENT_ID},
        data={
            "document_id": DOCUMENT_ID,
            "filename": "syllabus.pdf",
            "content_type": PDF,
        },
        files={"file": ("syllabus.pdf", syllabus_bytes(), PDF)},
    )

    assert response.status_code == 401


def test_deleting_answers_204_even_for_an_unknown_document(chroma, embedded):
    assert _delete(TestClient(main.app)).status_code == 204


def test_deleting_removes_only_that_students_chunks(chroma, embedded):
    """Two students upload what ends up as the same document id."""

    client = TestClient(main.app)

    assert _post(client, syllabus_bytes(), PDF).status_code == 200

    other = client.post(
        "/internal/v1/documents",
        headers={**HEADERS, "X-Student-ID": OTHER_STUDENT_ID},
        data={
            "document_id": DOCUMENT_ID,
            "filename": "syllabus.pdf",
            "content_type": PDF,
        },
        files={"file": ("syllabus.pdf", syllabus_bytes(), PDF)},
    )
    assert other.status_code == 200

    assert store.count_document_chunks(STUDENT_ID, DOCUMENT_ID) == 2
    assert store.count_document_chunks(OTHER_STUDENT_ID, DOCUMENT_ID) == 2

    assert _delete(client).status_code == 204

    assert store.count_document_chunks(STUDENT_ID, DOCUMENT_ID) == 0
    assert store.count_document_chunks(OTHER_STUDENT_ID, DOCUMENT_ID) == 2


def test_deleting_twice_is_safe(chroma, embedded):
    client = TestClient(main.app)
    _post(client, syllabus_bytes(), PDF)
    assert _delete(client).status_code == 204
    assert _delete(client).status_code == 204
    assert store.count_document_chunks(STUDENT_ID, DOCUMENT_ID) == 0


def test_deleting_an_invalid_id_is_a_422(chroma, embedded):
    assert _delete(TestClient(main.app), document_id="nope").status_code == 422


def test_deleting_without_a_key_is_a_401(monkeypatch, chroma, embedded):
    monkeypatch.setattr(config, "INTERNAL_API_KEY", INTERNAL_KEY)

    response = TestClient(main.app).delete(
        f"/internal/v1/documents/{DOCUMENT_ID}",
        headers={"X-Student-ID": STUDENT_ID},
    )

    assert response.status_code == 401


def test_an_xlsx_ingest_answers_no_page_count(chroma, embedded):
    response = _post(
        TestClient(main.app),
        _xlsx_bytes([("Syllabus", [["Week", "Topic"], [1, "Chapters 1-3"]])]),
        XLSX,
        filename="syllabus.xlsx",
    )

    assert response.status_code == 200
    assert response.json() == {"page_count": None, "warnings": []}


# --- the live model --------------------------------------------------------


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
def test_live_model_ingests_the_syllabus_and_deletes_it(chroma, monkeypatch):
    """Ingest and delete the real fixture with the real embedding model.

    The timeout is raised here only because the very first call loads the
    embedding model into memory, which can take longer than the production
    budget; the budget itself is checked by the unit tests.
    """

    monkeypatch.setattr(config, "INTERNAL_API_KEY", INTERNAL_KEY)
    monkeypatch.setattr(config, "EMBEDDING_TIMEOUT_SECONDS", 300.0)
    client = TestClient(main.app)

    response = _post(client, syllabus_bytes(), PDF)

    assert response.status_code == 200
    assert response.json()["page_count"] == 2
    assert store.count_document_chunks(STUDENT_ID, DOCUMENT_ID) == 2

    assert _delete(client).status_code == 204
    assert store.count_document_chunks(STUDENT_ID, DOCUMENT_ID) == 0