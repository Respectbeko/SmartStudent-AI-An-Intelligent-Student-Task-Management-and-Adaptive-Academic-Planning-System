"""Documents, the academic assistant and document task extraction (Sprint 4,
contract "Documents and academic assistant" and "Backend decisions (Sprint 4)").

The fake AI service answers each internal call by path (`FakeAIService.routes`);
document processing runs right after the upload's response (inline).
"""

import asyncio
import io
import json
import struct
import threading
import time
import uuid
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx2
import pytest
from fastapi import HTTPException, Request
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.ai_client import INSUFFICIENT_EVIDENCE, AIClient, SourceDocument, clean_citations, parse_answer
from app.config import Settings
from app.main import create_app
from app.documents import PROCESSING_FAILED, retry_deletions
from app.models import Document, DocumentStatus, Job, JobStatus, PendingDocumentDeletion, Student
from app.task_extraction import (
    DOCUMENT_GONE,
    EXTRACTION_AI_UNAVAILABLE,
    EXTRACTION_FAILED,
    ExtractionRequest,
    run_task_extraction_job,
)
from app.uploads import (
    DOCX,
    IMAGE_UNREADABLE,
    JPEG,
    PDF,
    PDF_PASSWORD,
    PDF_UNREADABLE,
    PNG,
    TOO_LARGE,
    TYPE_MISMATCH,
    UNPACKS_TOO_LARGE,
    UNSUPPORTED,
    XLSX,
    clean_filename,
    detect_type,
    image_pixels,
    read_upload,
)
from tests.conftest import TEST_INTERNAL_KEY, TEST_SECRET, FakeAIService
from tests.test_mcp import call

DOCS = "/api/v1/documents"
ASK = "/api/v1/assistant/ask"
EXTRACT = "/api/v1/tasks/extract"
JOBS = "/api/v1/jobs"
CHAT = "/api/v1/chat/messages"
AI_DOCS = "/internal/v1/documents"
AI_ASK = "/internal/v1/ask"
AI_EXTRACT = "/internal/v1/extract-tasks"
AI_CHAT = "/internal/v1/chat"

MAX_FILE = 200_000  # small limits keep the tests fast
MAX_DOCS = 3
MAX_PAGES = 5
MAX_UNPACKED = 1_000_000
MAX_PIXELS = 1_000_000
DOCUMENT_FIELDS = {"id", "filename", "content_type", "status", "page_count", "error_message", "uploaded_at"}
NOW = datetime(2026, 11, 27, 12, 0, tzinfo=timezone.utc)


class Clock:
    def __init__(self) -> None:
        self.now = NOW

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        ENVIRONMENT="test",
        DATABASE_URL="sqlite://",
        SECRET_KEY=TEST_SECRET,
        INTERNAL_API_KEY=TEST_INTERNAL_KEY,
        UPLOAD_DIR=tmp_path / "uploads",
        MAX_FILE_SIZE_BYTES=MAX_FILE,
        MAX_DOCUMENTS_PER_STUDENT=MAX_DOCS,
        MAX_DOCUMENT_PAGES=MAX_PAGES,
        MAX_UNPACKED_BYTES=MAX_UNPACKED,
        MAX_IMAGE_PIXELS=MAX_PIXELS,
        _env_file=None,  # type: ignore[call-arg]
    )


@pytest.fixture
def clock(api: TestClient) -> Clock:
    fixed = Clock()
    api.app.state.clock = fixed  # type: ignore[attr-defined]
    return fixed


@pytest.fixture(autouse=True)
def inline_processing(api: TestClient, clock: Clock, fake_ai: FakeAIService) -> None:
    api.app.state.documents.inline = True  # type: ignore[attr-defined]
    fake_ai.routes[("POST", AI_DOCS)] = (200, {"page_count": None, "warnings": []})
    fake_ai.routes[("DELETE", AI_DOCS + "/")] = (204, None)


# --- Files ---------------------------------------------------------------------


def pdf_bytes(pages: int = 3, password: str | None = None) -> bytes:
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=72, height=72)
    if password is not None:
        writer.encrypt(user_password=password, owner_password="owner-" + password)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def png_bytes(width: int = 10, height: int = 10) -> bytes:
    ihdr = struct.pack(">II", width, height) + b"\x08\x02\x00\x00\x00"
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + ihdr + b"\x00\x00\x00\x00" + b"\x00" * 20


def jpeg_bytes(width: int = 10, height: int = 10) -> bytes:
    app0 = b"\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00" + b"\x00" * 9
    sof = b"\xff\xc0" + struct.pack(">HBHHB", 11, 8, height, width, 1) + b"\x01\x11\x00"
    return b"\xff\xd8" + app0 + sof + b"\xff\xd9"


def zip_bytes(names: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in names.items():
            archive.writestr(name, content)
    return out.getvalue()


def docx_bytes() -> bytes:
    return zip_bytes({"[Content_Types].xml": b"<Types/>", "word/document.xml": b"<w:document/>"})


def xlsx_bytes() -> bytes:
    return zip_bytes({"[Content_Types].xml": b"<Types/>", "xl/workbook.xml": b"<workbook/>"})


def upload(
    api: TestClient, headers: dict[str, str], content: bytes | None = None, *, name: str = "notes.pdf", kind: str = PDF
) -> Any:
    return api.post(DOCS, files={"file": (name, pdf_bytes() if content is None else content, kind)}, headers=headers)


def uploaded(api: TestClient, headers: dict[str, str], **kwargs: Any) -> dict[str, Any]:
    response = upload(api, headers, **kwargs)
    assert response.status_code == 202, response.text
    return response.json()


def get_doc(api: TestClient, headers: dict[str, str], document_id: str) -> dict[str, Any]:
    response = api.get(f"{DOCS}/{document_id}", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def stored_files(settings: Settings) -> list[str]:
    folder = settings.UPLOAD_DIR
    return sorted(p.name for p in folder.iterdir()) if folder.exists() else []


def rows(engine: Engine, model: type) -> list[Any]:
    with Session(engine) as session:
        return list(session.scalars(select(model)))


def me(api: TestClient, headers: dict[str, str]) -> str:
    return api.get("/api/v1/users/me", headers=headers).json()["id"]


def add_document(
    engine: Engine, email: str, status: DocumentStatus = DocumentStatus.READY, *,
    name: str = "lecture.pdf", pages: int | None = 10, uploaded_at: datetime = NOW,
    kind: str = PDF, started_at: datetime | None = None,
) -> str:
    with Session(engine) as session:
        student = session.scalar(select(Student).where(Student.email == email))
        assert student is not None
        document = Document(
            student_id=student.id, filename=name, content_type=kind, file_path="x",
            file_size_bytes=1, status=status, page_count=pages, uploaded_at=uploaded_at,
            processing_started_at=started_at,
        )
        session.add(document)
        session.commit()
        return str(document.id)


def multipart_fields(request: httpx2.Request) -> dict[str, Any]:
    """The form fields and the file of a multipart request the backend sent."""
    boundary = request.headers["content-type"].split("boundary=")[1].encode()
    fields: dict[str, Any] = {}
    for part in request.content.split(b"--" + boundary):
        if b"\r\n\r\n" not in part:
            continue
        head, _, body = part.partition(b"\r\n\r\n")
        body = body.removesuffix(b"\r\n")
        name = head.split(b'name="')[1].split(b'"')[0].decode()
        fields[name] = body if b"filename=" in head else body.decode()
    return fields


# --- Upload --------------------------------------------------------------------


def test_upload_answers_202_stores_the_file_and_processing_makes_it_ready(
    api: TestClient, ada: dict[str, str], fake_ai: FakeAIService, settings: Settings
) -> None:
    content = pdf_bytes(pages=3)
    response = upload(api, ada, content, name="os-lecture-7.pdf")

    assert response.status_code == 202, response.text
    body = response.json()
    assert set(body) == DOCUMENT_FIELDS
    assert body["status"] == "processing"
    assert body["filename"] == "os-lecture-7.pdf"
    assert body["content_type"] == PDF
    assert body["uploaded_at"].endswith("Z")
    # Stored under UPLOAD_DIR, named by the id, never by the uploaded name.
    assert stored_files(settings) == [body["id"]]
    assert (settings.UPLOAD_DIR / body["id"]).read_bytes() == content

    # Processing ran after the response: the file went to the AI service.
    request = fake_ai.requests[-1]
    assert (request.method, request.url.path) == ("POST", AI_DOCS)
    assert request.headers["X-Internal-API-Key"] == TEST_INTERNAL_KEY
    assert request.headers["X-Student-ID"] == me(api, ada)
    fields = multipart_fields(request)
    assert fields == {
        "document_id": body["id"], "filename": "os-lecture-7.pdf", "content_type": PDF, "file": content,
    }
    assert "student_id" not in fields  # the student is in the header only

    ready = get_doc(api, ada, body["id"])
    assert ready["status"] == "ready"
    assert ready["page_count"] == 3  # counted by the backend for PDFs
    assert ready["error_message"] is None


@pytest.mark.parametrize(
    ("content", "kind", "pages"),
    [(png_bytes(), PNG, None), (jpeg_bytes(), JPEG, None), (docx_bytes(), DOCX, 4), (xlsx_bytes(), XLSX, None)],
)
def test_every_supported_type_is_accepted(
    api: TestClient, ada: dict[str, str], fake_ai: FakeAIService, content: bytes, kind: str, pages: int | None
) -> None:
    # The AI service answers a page count; only DOCX takes it (XLSX and images have none).
    fake_ai.routes[("POST", AI_DOCS)] = (200, {"page_count": 4, "warnings": ["ok"]})
    document = uploaded(api, ada, content=content, kind=kind, name="file")

    assert document["content_type"] == kind
    ready = get_doc(api, ada, document["id"])
    assert (ready["status"], ready["page_count"]) == ("ready", pages)


def test_a_content_type_with_parameters_and_upper_case_is_accepted(api: TestClient, ada: dict[str, str]) -> None:
    assert uploaded(api, ada, kind="Application/PDF; charset=binary")["content_type"] == PDF


@pytest.mark.parametrize(
    ("raw", "clean"),
    [
        ("../../etc/passwd.pdf", "passwd.pdf"),
        ("C:\\Users\\ada\\Desktop\\notes.pdf", "notes.pdf"),
        ("evil\x00name\u202e.pdf", "evilname.pdf"),
        ("  spaced   name.pdf ", "spaced name.pdf"),
        ("", "document"),
        ("folder/", "document"),
        ("..", "document"),
        ("a" * 300 + ".pdf", "a" * 255),
    ],
)
def test_filenames_are_cleaned(raw: str, clean: str) -> None:
    assert clean_filename(raw) == clean


def test_the_stored_name_is_cleaned_on_upload(api: TestClient, ada: dict[str, str], settings: Settings) -> None:
    document = uploaded(api, ada, name="../../secret/../syllabus.pdf")

    assert document["filename"] == "syllabus.pdf"
    assert stored_files(settings) == [document["id"]]


@pytest.mark.parametrize(
    ("content", "kind", "detail"),
    [
        (b"just some text", "text/plain", UNSUPPORTED),
        (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 100, "application/msword", UNSUPPORTED),  # .doc
        # Supported part types whose content is something else.
        (png_bytes(), PDF, TYPE_MISMATCH),
        (pdf_bytes(), PNG, TYPE_MISMATCH),
        (docx_bytes(), XLSX, TYPE_MISMATCH),
        (b"plain text pretending", PDF, UNSUPPORTED),
        (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 100, DOCX, UNSUPPORTED),  # old Word file as DOCX
        (zip_bytes({"readme.txt": b"hi"}), DOCX, UNSUPPORTED),  # a ZIP, but not a Word file
        (b"PK\x03\x04 broken zip", XLSX, UNSUPPORTED),
    ],
)
def test_unsupported_or_mismatching_files_are_415_and_nothing_is_kept(
    api: TestClient, ada: dict[str, str], engine: Engine, settings: Settings, fake_ai: FakeAIService,
    content: bytes, kind: str, detail: str,
) -> None:
    response = upload(api, ada, content, kind=kind)

    assert response.status_code == 415, response.text
    assert response.json() == {"detail": detail}
    assert stored_files(settings) == []
    assert rows(engine, Document) == []
    assert fake_ai.requests == []


def test_a_zip_bomb_is_415(api: TestClient, ada: dict[str, str], settings: Settings) -> None:
    bomb = zip_bytes({"word/document.xml": b"\x00" * (MAX_UNPACKED + 1)})
    assert len(bomb) < MAX_FILE

    response = upload(api, ada, bomb, kind=DOCX)

    assert response.status_code == 415
    assert response.json() == {"detail": UNPACKS_TOO_LARGE}
    assert stored_files(settings) == []


def test_a_file_of_exactly_the_limit_is_accepted_and_one_byte_more_is_413(
    api: TestClient, ada: dict[str, str], settings: Settings
) -> None:
    pdf = pdf_bytes()
    exact = pdf + b"\n" * (MAX_FILE - len(pdf))

    assert upload(api, ada, exact).status_code == 202
    response = upload(api, ada, exact + b"\n")

    assert response.status_code == 413
    assert response.json() == {"detail": TOO_LARGE}
    assert len(stored_files(settings)) == 1


def test_a_huge_body_is_413_while_it_is_read_whatever_content_length_says(settings: Settings) -> None:
    # Straight at the ASGI level: TestClient would buffer the whole body first.
    boundary = "xyz"
    head = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="big.pdf"\r\n'
        "Content-Type: application/pdf\r\n\r\n%PDF-1.4\n"
    ).encode()
    pulled = 0

    async def receive() -> dict[str, Any]:
        nonlocal pulled
        pulled += 1
        if pulled == 1:
            return {"type": "http.request", "body": head, "more_body": True}
        return {"type": "http.request", "body": b"0" * 65536, "more_body": pulled < 1000}  # 64 MB in all

    scope = {
        "type": "http", "method": "POST", "path": DOCS, "query_string": b"",
        "headers": [
            (b"content-type", f"multipart/form-data; boundary={boundary}".encode()),
            (b"content-length", b"1000"),  # a lie
        ],
    }

    with pytest.raises(HTTPException) as raised:
        asyncio.run(read_upload(Request(scope, receive), MAX_FILE))

    assert raised.value.status_code == 413
    assert raised.value.detail == TOO_LARGE
    assert pulled < 10  # stopped right after the limit, not after 64 MB


def test_without_a_file_part_the_upload_is_422(api: TestClient, ada: dict[str, str]) -> None:
    wrong_name = api.post(DOCS, files={"document": ("a.pdf", pdf_bytes(), PDF)}, headers=ada)
    json_body = api.post(DOCS, json={"file": "a.pdf"}, headers=ada)
    no_body = api.post(DOCS, headers=ada)

    for response in (wrong_name, json_body, no_body):
        assert response.status_code == 422, response.text
        assert response.json()["detail"][0]["msg"] == "File is required."


def test_upload_needs_a_token(api: TestClient, settings: Settings) -> None:
    response = api.post(DOCS, files={"file": ("a.pdf", pdf_bytes(), PDF)})

    assert response.status_code == 401
    assert stored_files(settings) == []


def test_a_student_can_have_at_most_the_document_limit(
    api: TestClient, ada: dict[str, str], bob: dict[str, str], engine: Engine, settings: Settings
) -> None:
    for _ in range(MAX_DOCS - 1):
        uploaded(api, ada)
    add_document(engine, "ada@uni.edu", DocumentStatus.FAILED)  # failed ones count too
    uploaded(api, bob)  # another student's don't

    response = upload(api, ada)

    assert response.status_code == 409
    assert response.json() == {"detail": f"You have {MAX_DOCS} documents. Delete one to upload another."}
    assert len(stored_files(settings)) == MAX_DOCS  # 2 of Ada's (one is only a row) + Bob's

    first = api.get(DOCS, headers=ada).json()[-1]
    assert api.delete(f"{DOCS}/{first['id']}", headers=ada).status_code == 204
    assert upload(api, ada).status_code == 202


# --- List and get ----------------------------------------------------------------


def test_the_list_is_the_students_own_newest_first(
    api: TestClient, ada: dict[str, str], bob: dict[str, str], clock: Clock
) -> None:
    first = uploaded(api, ada, name="first.pdf")
    clock.now = NOW + timedelta(minutes=1)
    second = uploaded(api, ada, name="second.pdf")
    uploaded(api, bob, name="bobs.pdf")

    listed = api.get(DOCS, headers=ada).json()

    assert [d["filename"] for d in listed] == ["second.pdf", "first.pdf"]
    assert all(set(d) == DOCUMENT_FIELDS for d in listed)
    assert listed[0]["id"] == second["id"] and listed[1]["id"] == first["id"]


def test_another_students_unknown_or_malformed_document_is_404(
    api: TestClient, ada: dict[str, str], bob: dict[str, str]
) -> None:
    document = uploaded(api, ada)

    for path in (document["id"], str(uuid.uuid4()), "not-an-id"):
        headers = bob if path == document["id"] else ada
        assert api.get(f"{DOCS}/{path}", headers=headers).status_code == 404
        assert api.delete(f"{DOCS}/{path}", headers=headers).status_code == 404
    assert get_doc(api, ada, document["id"])["status"] == "ready"


# --- Processing ------------------------------------------------------------------


def test_the_ai_service_being_down_fails_the_document(
    api: TestClient, ada: dict[str, str], fake_ai: FakeAIService
) -> None:
    fake_ai.error = httpx2.ConnectError("refused")
    document = uploaded(api, ada)

    failed = get_doc(api, ada, document["id"])
    assert (failed["status"], failed["error_message"]) == ("failed", PROCESSING_FAILED)


@pytest.mark.parametrize(
    ("status", "body"),
    [(500, {"detail": "boom"}), (404, {"detail": "Not Found"}), (200, ["not", "an", "object"]), (422, {"x": 1})],
)
def test_an_unusable_answer_fails_the_document_with_the_generic_message(
    api: TestClient, ada: dict[str, str], fake_ai: FakeAIService, status: int, body: Any
) -> None:
    fake_ai.routes[("POST", AI_DOCS)] = (status, body)
    document = uploaded(api, ada)

    assert get_doc(api, ada, document["id"])["error_message"] == PROCESSING_FAILED


def test_the_ai_services_reason_for_an_unreadable_file_is_shown_cut(
    api: TestClient, ada: dict[str, str], fake_ai: FakeAIService
) -> None:
    fake_ai.routes[("POST", AI_DOCS)] = (422, {"error_message": "  The scan has\nno readable text. " + "x" * 400})
    document = uploaded(api, ada)

    failed = get_doc(api, ada, document["id"])
    assert failed["status"] == "failed"
    assert failed["error_message"].startswith("The scan has no readable text. xxx")
    assert len(failed["error_message"]) == 300


def test_a_pdf_with_too_many_pages_fails_without_the_ai(
    api: TestClient, ada: dict[str, str], fake_ai: FakeAIService
) -> None:
    document = uploaded(api, ada, content=pdf_bytes(pages=MAX_PAGES + 1))

    failed = get_doc(api, ada, document["id"])
    assert failed["status"] == "failed"
    assert failed["error_message"] == f"This document has {MAX_PAGES + 1} pages. Documents can have at most {MAX_PAGES} pages."
    assert [r for r in fake_ai.requests if r.url.path == AI_DOCS] == []


def test_a_pdf_with_the_page_limit_is_fine(api: TestClient, ada: dict[str, str]) -> None:
    document = uploaded(api, ada, content=pdf_bytes(pages=MAX_PAGES))
    assert get_doc(api, ada, document["id"])["page_count"] == MAX_PAGES


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b"%PDF-1.4\nthis is not really a pdf", PDF_UNREADABLE),
        (pdf_bytes(password="secret"), PDF_PASSWORD),
    ],
)
def test_a_broken_or_password_protected_pdf_fails_without_the_ai(
    api: TestClient, ada: dict[str, str], fake_ai: FakeAIService, content: bytes, message: str
) -> None:
    document = uploaded(api, ada, content=content)

    assert get_doc(api, ada, document["id"])["error_message"] == message
    assert fake_ai.requests == []


def test_a_pdf_encrypted_without_a_password_opens(api: TestClient, ada: dict[str, str]) -> None:
    document = uploaded(api, ada, content=pdf_bytes(pages=2, password=""))
    assert get_doc(api, ada, document["id"])["page_count"] == 2


@pytest.mark.parametrize(("content", "kind"), [(png_bytes(2000, 600), PNG), (jpeg_bytes(1001, 1000), JPEG)])
def test_an_image_over_the_pixel_limit_fails_without_the_ai(
    api: TestClient, ada: dict[str, str], fake_ai: FakeAIService, content: bytes, kind: str
) -> None:
    document = uploaded(api, ada, content=content, kind=kind)

    failed = get_doc(api, ada, document["id"])
    assert failed["status"] == "failed"
    assert "megapixels" in failed["error_message"]
    assert fake_ai.requests == []


def test_an_image_without_a_readable_size_fails(api: TestClient, ada: dict[str, str]) -> None:
    document = uploaded(api, ada, content=b"\xff\xd8\xff\xe0 truncated", kind=JPEG)
    assert get_doc(api, ada, document["id"])["error_message"] == IMAGE_UNREADABLE


def test_a_docx_the_ai_counts_over_the_limit_fails(
    api: TestClient, ada: dict[str, str], fake_ai: FakeAIService
) -> None:
    fake_ai.routes[("POST", AI_DOCS)] = (200, {"page_count": MAX_PAGES + 1, "warnings": []})
    document = uploaded(api, ada, content=docx_bytes(), kind=DOCX)

    assert get_doc(api, ada, document["id"])["status"] == "failed"


@pytest.mark.parametrize("page_count", ["12", True, 0, -3, 2.5, None])
def test_an_odd_docx_page_count_from_the_ai_becomes_null(
    api: TestClient, ada: dict[str, str], fake_ai: FakeAIService, page_count: Any
) -> None:
    fake_ai.routes[("POST", AI_DOCS)] = (200, {"page_count": page_count})
    document = uploaded(api, ada, content=docx_bytes(), kind=DOCX)

    ready = get_doc(api, ada, document["id"])
    assert (ready["status"], ready["page_count"]) == ("ready", None)


def test_a_pdf_keeps_the_backends_page_count(api: TestClient, ada: dict[str, str], fake_ai: FakeAIService) -> None:
    fake_ai.routes[("POST", AI_DOCS)] = (200, {"page_count": 99})
    document = uploaded(api, ada, content=pdf_bytes(pages=2))

    assert get_doc(api, ada, document["id"])["page_count"] == 2


def test_a_document_processing_too_long_is_reported_failed(
    api: TestClient, ada: dict[str, str], engine: Engine, clock: Clock
) -> None:
    long_ago = NOW - timedelta(hours=1)
    working = add_document(
        engine, "ada@uni.edu", DocumentStatus.PROCESSING, uploaded_at=long_ago, started_at=NOW - timedelta(minutes=14)
    )
    stuck = add_document(
        engine, "ada@uni.edu", DocumentStatus.PROCESSING, uploaded_at=long_ago, started_at=NOW - timedelta(minutes=15)
    )

    assert get_doc(api, ada, working)["status"] == "processing"
    listed = {d["id"]: d for d in api.get(DOCS, headers=ada).json()}
    assert (listed[stuck]["status"], listed[stuck]["error_message"]) == ("failed", PROCESSING_FAILED)

    clock.now = NOW + timedelta(minutes=1)
    assert get_doc(api, ada, working)["status"] == "failed"


def store_file(settings: Settings) -> None:
    """The stored file of the documents add_document creates (`file_path` "x")."""
    settings.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    (settings.UPLOAD_DIR / "x").write_bytes(pdf_bytes(pages=2))


def restarted_app(api: TestClient, clock: Clock) -> Any:
    """A second app on the same database, as after a restart (a lifespan runs once per app)."""
    app = create_app(api.app.state.settings, ai_client=api.app.state.ai_client)  # type: ignore[attr-defined]
    app.state.session_factory = api.app.state.session_factory  # type: ignore[attr-defined]
    app.state.clock = clock
    app.state.documents.inline = True
    return app


def test_waiting_for_its_turn_doesnt_count_towards_the_15_minutes(
    api: TestClient, ada: dict[str, str], engine: Engine, fake_ai: FakeAIService, clock: Clock, settings: Settings
) -> None:
    store_file(settings)
    # Queued behind slow documents: uploaded 40 minutes ago, not started yet.
    waiting = add_document(engine, "ada@uni.edu", DocumentStatus.PROCESSING, uploaded_at=NOW - timedelta(minutes=40))

    assert get_doc(api, ada, waiting)["status"] == "processing"
    assert api.get(DOCS, headers=ada).json()[0]["status"] == "processing"

    api.app.state.documents.process(uuid.UUID(waiting))  # type: ignore[attr-defined]  # its turn

    assert [r.url.path for r in fake_ai.requests] == [AI_DOCS]
    assert get_doc(api, ada, waiting)["status"] == "ready"


def test_a_document_that_never_got_its_turn_is_failed_after_a_day(
    api: TestClient, ada: dict[str, str], engine: Engine, clock: Clock, settings: Settings
) -> None:
    uploaded_at = NOW - timedelta(hours=settings.DOCUMENT_QUEUE_STALE_HOURS) + timedelta(seconds=1)
    lost = add_document(engine, "ada@uni.edu", DocumentStatus.PROCESSING, uploaded_at=uploaded_at)

    assert get_doc(api, ada, lost)["status"] == "processing"
    clock.now = NOW + timedelta(seconds=1)
    failed = get_doc(api, ada, lost)
    assert (failed["status"], failed["error_message"]) == ("failed", PROCESSING_FAILED)


def test_waiting_documents_are_queued_again_when_the_backend_starts(
    api: TestClient, ada: dict[str, str], engine: Engine, fake_ai: FakeAIService, clock: Clock, settings: Settings
) -> None:
    store_file(settings)
    older = add_document(engine, "ada@uni.edu", DocumentStatus.PROCESSING, uploaded_at=NOW - timedelta(minutes=30))
    newer = add_document(engine, "ada@uni.edu", DocumentStatus.PROCESSING, uploaded_at=NOW - timedelta(minutes=20))
    # Interrupted while being processed: left to the 15-minute rule, not sent again.
    interrupted = add_document(
        engine, "ada@uni.edu", DocumentStatus.PROCESSING, uploaded_at=NOW - timedelta(minutes=30),
        started_at=NOW - timedelta(minutes=5),
    )
    ready = add_document(engine, "ada@uni.edu")

    with TestClient(restarted_app(api, clock)):
        pass

    sent = [multipart_fields(r)["document_id"] for r in fake_ai.requests if r.url.path == AI_DOCS]
    assert sent == [older, newer]
    assert get_doc(api, ada, older)["status"] == "ready"
    assert get_doc(api, ada, newer)["status"] == "ready"
    assert get_doc(api, ada, interrupted)["status"] == "processing"
    assert get_doc(api, ada, ready)["status"] == "ready"


def test_a_failing_resume_doesnt_stop_the_backend_starting(
    api: TestClient, clock: Clock, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def database_down() -> int:
        raise RuntimeError("database down")

    app = restarted_app(api, clock)
    monkeypatch.setattr(app.state.documents, "resume", database_down)

    with TestClient(app) as restarted:
        assert restarted.get("/api/v1/health").status_code == 200
    assert "queueing the waiting documents again failed" in caplog.text


def test_a_document_that_waited_too_long_for_its_turn_isnt_sent(
    api: TestClient, ada: dict[str, str], engine: Engine, fake_ai: FakeAIService, settings: Settings
) -> None:
    uploaded_at = NOW - timedelta(hours=settings.DOCUMENT_QUEUE_STALE_HOURS)
    stuck = add_document(engine, "ada@uni.edu", DocumentStatus.PROCESSING, uploaded_at=uploaded_at)

    api.app.state.documents.process(uuid.UUID(stuck))  # type: ignore[attr-defined]

    assert fake_ai.requests == []
    assert get_doc(api, ada, stuck)["status"] == "failed"


def test_a_late_ai_answer_doesnt_revive_a_document_reported_failed(
    api: TestClient, ada: dict[str, str], engine: Engine, fake_ai: FakeAIService, clock: Clock
) -> None:
    def time_passes() -> None:
        clock.now = NOW + timedelta(minutes=16)

    fake_ai.on_request = time_passes
    document = uploaded(api, ada)

    # The app was told it failed while the AI service still worked on it.
    assert get_doc(api, ada, document["id"])["status"] == "failed"


# --- Delete ----------------------------------------------------------------------


def test_delete_removes_the_row_the_file_and_the_ais_chunks(
    api: TestClient, ada: dict[str, str], engine: Engine, fake_ai: FakeAIService, settings: Settings
) -> None:
    document = uploaded(api, ada)
    fake_ai.requests.clear()

    response = api.delete(f"{DOCS}/{document['id']}", headers=ada)

    assert response.status_code == 204
    assert response.content == b""
    assert api.get(f"{DOCS}/{document['id']}", headers=ada).status_code == 404
    assert stored_files(settings) == []
    request = fake_ai.requests[-1]
    assert (request.method, request.url.path) == ("DELETE", f"{AI_DOCS}/{document['id']}")
    assert request.headers["X-Internal-API-Key"] == TEST_INTERNAL_KEY
    assert request.headers["X-Student-ID"] == me(api, ada)
    assert rows(engine, PendingDocumentDeletion) == []
    # Deleting again: 404, which the app counts as success.
    assert api.delete(f"{DOCS}/{document['id']}", headers=ada).status_code == 404


def test_the_ai_services_delete_is_retried_until_it_answers(
    api: TestClient, ada: dict[str, str], engine: Engine, fake_ai: FakeAIService, clock: Clock
) -> None:
    document = uploaded(api, ada)
    fake_ai.routes[("DELETE", AI_DOCS + "/")] = (503, {"detail": "down"})

    assert api.delete(f"{DOCS}/{document['id']}", headers=ada).status_code == 204

    [pending] = rows(engine, PendingDocumentDeletion)
    assert (str(pending.document_id), pending.attempts) == (document["id"], 1)
    ai: AIClient = api.app.state.ai_client  # type: ignore[attr-defined]
    open_session = api.app.state.open_session  # type: ignore[attr-defined]
    assert retry_deletions(open_session, ai, clock) == 1
    assert rows(engine, PendingDocumentDeletion)[0].attempts == 2

    fake_ai.routes[("DELETE", AI_DOCS + "/")] = (404, {"detail": "unknown"})  # already gone counts as done
    assert retry_deletions(open_session, ai, clock) == 0
    assert rows(engine, PendingDocumentDeletion) == []


def test_a_document_deleted_while_the_ai_reads_it_is_deleted_there_again(
    api: TestClient, ada: dict[str, str], engine: Engine, fake_ai: FakeAIService
) -> None:
    def deleted_meanwhile() -> None:
        if fake_ai.requests[-1].method == "POST":
            with Session(engine) as session:
                for document in session.scalars(select(Document)):
                    session.delete(document)
                session.commit()

    fake_ai.on_request = deleted_meanwhile
    document = uploaded(api, ada)

    assert [(r.method, r.url.path) for r in fake_ai.requests] == [
        ("POST", AI_DOCS), ("DELETE", f"{AI_DOCS}/{document['id']}"),
    ]
    assert rows(engine, Document) == []
    assert rows(engine, PendingDocumentDeletion) == []


@pytest.mark.parametrize(
    ("answer", "content", "kind"),
    [
        ((503, {"detail": "down"}), None, PDF),
        ((422, {"error_message": "The scan has no readable text."}), None, PDF),
        ((200, {"page_count": MAX_PAGES + 1, "warnings": []}), "docx", DOCX),
    ],
)
def test_a_file_deleted_while_the_ai_reads_it_goes_also_when_the_ai_fails(
    api: TestClient,
    ada: dict[str, str],
    engine: Engine,
    fake_ai: FakeAIService,
    settings: Settings,
    answer: tuple[int, dict[str, Any]],
    content: str | None,
    kind: str,
) -> None:
    # The row is deleted, but the file stays: on Windows it can't be removed
    # while it's being sent, so the processor must remove it when it's done.
    def deleted_meanwhile() -> None:
        if fake_ai.requests[-1].method == "POST":
            with Session(engine) as session:
                for document in session.scalars(select(Document)):
                    session.delete(document)
                session.commit()

    fake_ai.routes[("POST", AI_DOCS)] = answer
    fake_ai.on_request = deleted_meanwhile
    uploaded(api, ada, content=docx_bytes() if content == "docx" else None, kind=kind)

    assert rows(engine, Document) == []
    assert stored_files(settings) == []


def test_tasks_from_a_deleted_document_stay(
    api: TestClient, ada: dict[str, str], fake_ai: FakeAIService
) -> None:
    document = uploaded(api, ada)
    fake_ai.routes[("POST", AI_EXTRACT)] = (200, {"proposals": [{"title": "Lab report"}], "warnings": []})
    job = api.post(EXTRACT, json={"document_id": document["id"]}, headers=ada).json()
    result_id = api.get(f"{JOBS}/{job['id']}", headers=ada).json()["result_id"]

    assert api.delete(f"{DOCS}/{document['id']}", headers=ada).status_code == 204

    [proposal] = api.get(f"{EXTRACT}/{result_id}", headers=ada).json()["proposed_tasks"]
    assert proposal["source_document_id"] == document["id"]


# --- assistant/ask ---------------------------------------------------------------


def ask(api: TestClient, headers: dict[str, str], **body: Any) -> Any:
    return api.post(ASK, json={"question": "What is round-robin?", "document_ids": None, **body}, headers=headers)


def citation(document_id: str, **fields: Any) -> dict[str, Any]:
    return {"document_id": document_id, "page": 3, "location": None, "excerpt": "Each process gets a time quantum.", **fields}


def test_ask_without_ready_documents_is_insufficient_evidence_without_the_ai(
    api: TestClient, ada: dict[str, str], engine: Engine, fake_ai: FakeAIService
) -> None:
    add_document(engine, "ada@uni.edu", DocumentStatus.PROCESSING)
    add_document(engine, "ada@uni.edu", DocumentStatus.FAILED)

    for response in (ask(api, ada), ask(api, ada, document_ids=[])):
        assert response.status_code == 200
        assert response.json() == {"status": "insufficient_evidence", "answer": None, "citations": []}
    assert fake_ai.requests == []


def test_ask_sends_the_explicit_list_of_ready_documents(
    api: TestClient, ada: dict[str, str], bob: dict[str, str], engine: Engine, fake_ai: FakeAIService
) -> None:
    older = add_document(engine, "ada@uni.edu", uploaded_at=NOW - timedelta(days=1))
    newer = add_document(engine, "ada@uni.edu")
    add_document(engine, "ada@uni.edu", DocumentStatus.PROCESSING)
    add_document(engine, "bob@uni.edu")
    fake_ai.routes[("POST", AI_ASK)] = (200, {"status": "insufficient_evidence", "answer": "Not found.", "citations": []})

    response = ask(api, ada, question="  What is round-robin?  ")

    assert response.json() == {"status": "insufficient_evidence", "answer": None, "citations": []}
    request = fake_ai.requests[-1]
    assert request.url.path == AI_ASK
    assert request.headers["X-Student-ID"] == me(api, ada)
    assert json.loads(request.content) == {
        "student_id": me(api, ada),
        "question": "What is round-robin?",
        "document_ids": [newer, older],
        "timezone": "Europe/Istanbul",
        "current_time_utc": "2026-11-25T09:30:00Z",
    }


def test_ask_checks_the_citations(api: TestClient, ada: dict[str, str], engine: Engine, fake_ai: FakeAIService) -> None:
    lecture = add_document(engine, "ada@uni.edu", name="os-lecture-7.pdf", pages=10)
    sheet = add_document(engine, "ada@uni.edu", name="grades.xlsx", pages=None)
    other = add_document(engine, "ada@uni.edu", DocumentStatus.FAILED)
    fake_ai.routes[("POST", AI_ASK)] = (200, {
        "status": "answered",
        "answer": "  Round-robin gives each process a fixed time quantum.  ",
        "citations": [
            citation(lecture, document_name="made-up.pdf"),           # name from the database
            citation(lecture, page=11, excerpt="Later page."),        # beyond page_count → null
            citation(lecture, page=True, excerpt="Odd page."),        # not a number → null
            citation(sheet, page=1, location="  Sheet 'Grades',\nrows 4–9 " + "y" * 300, excerpt="z" * 600),
            citation(other),                                           # not in the list sent
            citation(str(uuid.uuid4())),                               # unknown
            citation(lecture, source="web", url="https://example.com", excerpt="From the web."),  # not agreed yet
            citation(lecture, excerpt="   "),                         # no excerpt
            citation(lecture, document_name="made-up.pdf"),           # repeated
            "not a citation",
        ],
        "warnings": ["ignored"],
    })

    response = ask(api, ada)

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "answered"
    assert body["answer"] == "Round-robin gives each process a fixed time quantum."
    assert body["citations"] == [
        {"document_id": lecture, "document_name": "os-lecture-7.pdf", "page": 3, "location": None,
         "excerpt": "Each process gets a time quantum."},
        {"document_id": lecture, "document_name": "os-lecture-7.pdf", "page": None, "location": None,
         "excerpt": "Later page."},
        {"document_id": lecture, "document_name": "os-lecture-7.pdf", "page": None, "location": None,
         "excerpt": "Odd page."},
        {"document_id": sheet, "document_name": "grades.xlsx", "page": None,
         "location": ("Sheet 'Grades', rows 4–9 " + "y" * 300)[:200], "excerpt": "z" * 500},
    ]


def test_only_pdf_citations_keep_a_page(
    api: TestClient, ada: dict[str, str], engine: Engine, fake_ai: FakeAIService
) -> None:
    # The AI service answers a page_count for DOCX, but a citation's page is for PDFs only.
    notes = add_document(engine, "ada@uni.edu", name="notes.docx", pages=12, kind=DOCX)
    lecture = add_document(engine, "ada@uni.edu", name="lecture.pdf", pages=12)
    fake_ai.routes[("POST", AI_ASK)] = (200, {
        "status": "answered",
        "answer": "Text",
        "citations": [
            citation(notes, page=3, location="Section 2", excerpt="From the notes."),
            citation(lecture, page=3, excerpt="From the lecture."),
        ],
    })

    body = ask(api, ada).json()

    assert [(c["document_id"], c["page"], c["location"]) for c in body["citations"]] == [
        (notes, None, "Section 2"),
        (lecture, 3, None),
    ]


@pytest.mark.parametrize(
    "answer",
    [
        {"status": "answered", "answer": "Text", "citations": []},
        {"status": "answered", "answer": "Text", "citations": [{"document_id": "elsewhere", "excerpt": "x"}]},
        {"status": "answered", "answer": "   ", "citations": "CITATIONS"},
        {"status": "answered", "answer": None},
    ],
)
def test_answered_without_text_or_a_valid_citation_becomes_insufficient_evidence(
    api: TestClient, ada: dict[str, str], engine: Engine, fake_ai: FakeAIService, answer: dict[str, Any]
) -> None:
    add_document(engine, "ada@uni.edu")
    fake_ai.routes[("POST", AI_ASK)] = (200, answer)

    assert ask(api, ada).json() == {"status": "insufficient_evidence", "answer": None, "citations": []}


@pytest.mark.parametrize(
    ("status", "body", "error"),
    [
        (200, {"status": "maybe", "answer": "x"}, None),
        (200, ["no"], None),
        (500, {"detail": "boom"}, None),
        (200, {}, httpx2.ReadTimeout("slow")),
    ],
)
def test_ask_is_503_when_the_ai_fails(
    api: TestClient, ada: dict[str, str], engine: Engine, fake_ai: FakeAIService,
    status: int, body: Any, error: Exception | None,
) -> None:
    add_document(engine, "ada@uni.edu")
    fake_ai.routes[("POST", AI_ASK)] = (status, body)
    fake_ai.error = error

    response = ask(api, ada)

    assert response.status_code == 503
    assert response.json() == {"detail": "The AI assistant isn't available right now. Please try again in a moment."}


def test_ask_drops_citations_of_a_document_deleted_while_the_ai_answered(
    api: TestClient, ada: dict[str, str], engine: Engine, fake_ai: FakeAIService
) -> None:
    kept = add_document(engine, "ada@uni.edu", name="kept.pdf")
    gone = add_document(engine, "ada@uni.edu", name="gone.pdf")

    def delete_one() -> None:
        with Session(engine) as session:
            session.delete(session.get(Document, uuid.UUID(gone)))
            session.commit()

    fake_ai.on_request = delete_one
    fake_ai.routes[("POST", AI_ASK)] = (200, {"status": "answered", "answer": "A", "citations": [citation(gone), citation(kept)]})

    assert [c["document_name"] for c in ask(api, ada).json()["citations"]] == ["kept.pdf"]


def test_ask_is_insufficient_when_only_deleted_documents_were_cited(
    api: TestClient, ada: dict[str, str], engine: Engine, fake_ai: FakeAIService
) -> None:
    gone = add_document(engine, "ada@uni.edu")

    def delete_it() -> None:
        with Session(engine) as session:
            session.delete(session.get(Document, uuid.UUID(gone)))
            session.commit()

    fake_ai.on_request = delete_it
    fake_ai.routes[("POST", AI_ASK)] = (200, {"status": "answered", "answer": "A", "citations": [citation(gone)]})

    assert ask(api, ada).json()["status"] == "insufficient_evidence"


def test_ask_checks_the_chosen_documents(
    api: TestClient, ada: dict[str, str], bob: dict[str, str], engine: Engine, fake_ai: FakeAIService
) -> None:
    ready = add_document(engine, "ada@uni.edu")
    processing = add_document(engine, "ada@uni.edu", DocumentStatus.PROCESSING)
    failed = add_document(engine, "ada@uni.edu", DocumentStatus.FAILED)
    bobs = add_document(engine, "bob@uni.edu")

    assert ask(api, ada, document_ids=[str(uuid.uuid4())]).status_code == 404
    assert ask(api, ada, document_ids=[ready, bobs]).status_code == 404
    assert ask(api, ada, document_ids=[ready, processing]).status_code == 409
    assert ask(api, ada, document_ids=[failed]).status_code == 409
    assert fake_ai.requests == []

    fake_ai.routes[("POST", AI_ASK)] = (200, {"status": "insufficient_evidence"})
    assert ask(api, ada, document_ids=[ready, ready]).status_code == 200
    assert fake_ai.last_body["document_ids"] == [ready]


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ({"question": "   "}, "Question can't be empty."),
        ({"question": "x" * 2001}, "Question can have at most 2000 characters."),
        ({}, "Question is required."),
        ({"question": "Q", "document_ids": ["not-an-id"]}, "Documents isn't a valid id."),
    ],
)
def test_ask_validates_the_request(api: TestClient, ada: dict[str, str], body: dict[str, Any], message: str) -> None:
    response = api.post(ASK, json=body, headers=ada)

    assert response.status_code == 422
    assert response.json()["detail"][0]["msg"] == message


def test_ask_needs_a_token(api: TestClient) -> None:
    assert api.post(ASK, json={"question": "Q"}).status_code == 401


# --- Chat with documents ---------------------------------------------------------


def test_chat_sends_the_ready_documents_and_stores_checked_citations(
    api: TestClient, ada: dict[str, str], engine: Engine, fake_ai: FakeAIService
) -> None:
    lecture = add_document(engine, "ada@uni.edu", name="os-lecture-7.pdf")
    add_document(engine, "ada@uni.edu", DocumentStatus.PROCESSING)
    fake_ai.routes[("POST", AI_CHAT)] = (200, {
        "content": "Round-robin uses a time quantum.",
        "proposals": [],
        "citations": [citation(lecture, document_name="x"), citation(str(uuid.uuid4()))],
        "warnings": [],
    })

    response = api.post(CHAT, json={"message": "Explain round-robin", "client_message_id": str(uuid.uuid4())}, headers=ada)

    assert response.status_code == 200, response.text
    assert fake_ai.last_body["document_ids"] == [lecture]
    expected = [{"document_id": lecture, "document_name": "os-lecture-7.pdf", "page": 3, "location": None,
                 "excerpt": "Each process gets a time quantum."}]
    body = response.json()
    assert body["reply"]["citations"] == expected
    messages = api.get(f"/api/v1/chat/conversations/{body['conversation_id']}/messages", headers=ada).json()
    assert [m["citations"] for m in messages] == [[], expected]


def test_a_repeated_chat_message_returns_the_stored_citations(
    api: TestClient, ada: dict[str, str], engine: Engine, fake_ai: FakeAIService
) -> None:
    lecture = add_document(engine, "ada@uni.edu")
    fake_ai.routes[("POST", AI_CHAT)] = (200, {"content": "A", "citations": [citation(lecture)]})
    body = {"message": "Q", "client_message_id": str(uuid.uuid4())}

    first = api.post(CHAT, json=body, headers=ada).json()
    calls = len(fake_ai.requests)
    again = api.post(CHAT, json=body, headers=ada).json()

    assert again == first
    assert len(fake_ai.requests) == calls
    assert len(again["reply"]["citations"]) == 1


def test_chat_with_chosen_documents_checks_them(
    api: TestClient, ada: dict[str, str], bob: dict[str, str], engine: Engine, fake_ai: FakeAIService
) -> None:
    processing = add_document(engine, "ada@uni.edu", DocumentStatus.PROCESSING)
    bobs = add_document(engine, "bob@uni.edu")

    assert api.post(CHAT, json={"message": "Q", "document_ids": [bobs]}, headers=ada).status_code == 404
    assert api.post(CHAT, json={"message": "Q", "document_ids": [processing]}, headers=ada).status_code == 409
    assert fake_ai.requests == []


# --- tasks/extract with a document -------------------------------------------------


def test_extracting_from_a_document_is_a_job_with_its_result_kept_24_hours(
    api: TestClient, ada: dict[str, str], bob: dict[str, str], engine: Engine, fake_ai: FakeAIService, clock: Clock
) -> None:
    document = add_document(engine, "ada@uni.edu", name="syllabus.pdf")
    fake_ai.routes[("POST", AI_EXTRACT)] = (200, {
        "proposals": [
            {"title": "Lab report", "due_date": "2026-12-04", "category": "Assignment",
             "source_document_id": str(uuid.uuid4())},  # the AI's id is never used
            {"title": "Midterm", "category": "exam"},
        ],
        "warnings": ["No deadline found for 1 task."],
    })

    response = api.post(EXTRACT, json={"document_id": document}, headers=ada)

    assert response.status_code == 202, response.text
    job = response.json()
    assert (job["type"], job["status"]) == ("task_extraction", "queued")
    request = fake_ai.requests[-1]
    assert request.url.path == AI_EXTRACT
    assert json.loads(request.content) == {
        "student_id": me(api, ada), "document_id": document,
        "timezone": "Europe/Istanbul", "current_time_utc": "2026-11-25T09:30:00Z",
    }

    finished = api.get(f"{JOBS}/{job['id']}", headers=ada).json()
    assert finished["status"] == "succeeded"
    result = api.get(f"{EXTRACT}/{finished['result_id']}", headers=ada)
    assert result.status_code == 200
    body = result.json()
    assert body["warnings"] == ["No deadline found for 1 task."]
    assert [p["title"] for p in body["proposed_tasks"]] == ["Lab report", "Midterm"]
    assert {p["source_document_id"] for p in body["proposed_tasks"]} == {document}
    assert body["proposed_tasks"][0]["category"] == "assignment"

    # Confirmed like any proposal.
    confirm = {"tasks": [{"proposal_id": body["proposed_tasks"][1]["id"], "title": "Midterm", "priority": "high"}]}
    assert api.post("/api/v1/tasks/proposals/confirm", json=confirm, headers=ada).status_code == 201

    assert api.get(f"{EXTRACT}/{finished['result_id']}", headers=bob).status_code == 404
    assert api.get(f"{EXTRACT}/{uuid.uuid4()}", headers=ada).status_code == 404
    assert api.get(f"{EXTRACT}/nope", headers=ada).status_code == 404
    clock.now = NOW + timedelta(hours=24)
    assert api.get(f"{EXTRACT}/{finished['result_id']}", headers=ada).status_code == 404


def test_the_extraction_job_fails_readably_when_the_ai_does(
    api: TestClient, ada: dict[str, str], engine: Engine, fake_ai: FakeAIService
) -> None:
    document = add_document(engine, "ada@uni.edu")
    fake_ai.routes[("POST", AI_EXTRACT)] = (503, {"detail": "busy"})

    job = api.post(EXTRACT, json={"document_id": document}, headers=ada).json()

    finished = api.get(f"{JOBS}/{job['id']}", headers=ada).json()
    assert (finished["status"], finished["error_message"], finished["result_id"]) == (
        "failed", EXTRACTION_AI_UNAVAILABLE, None,
    )


def test_the_extraction_job_fails_when_the_document_went_away(
    api: TestClient, ada: dict[str, str], engine: Engine, settings: Settings, clock: Clock
) -> None:
    document = add_document(engine, "ada@uni.edu")
    with Session(engine) as session:
        student_id = session.scalar(select(Student.id).where(Student.email == "ada@uni.edu"))
        job = Job(student_id=student_id, type="task_extraction", status=JobStatus.QUEUED, created_at=NOW, updated_at=NOW)
        session.add(job)
        session.delete(session.get(Document, uuid.UUID(document)))
        session.commit()
        job_id = job.id

    run_task_extraction_job(
        job_id,
        ExtractionRequest(student_id=student_id, document_id=uuid.UUID(document), zone=ZoneInfo("UTC")),
        open_session=api.app.state.open_session,  # type: ignore[attr-defined]
        ai=api.app.state.ai_client,  # type: ignore[attr-defined]
        settings=settings,
        clock=clock,
    )

    finished = api.get(f"{JOBS}/{job_id}", headers=ada).json()
    assert (finished["status"], finished["error_message"]) == ("failed", DOCUMENT_GONE)


def test_an_extraction_job_may_run_longer_than_a_plan_but_not_forever(
    api: TestClient, ada: dict[str, str], engine: Engine, clock: Clock
) -> None:
    with Session(engine) as session:
        student_id = session.scalar(select(Student.id).where(Student.email == "ada@uni.edu"))
        job = Job(student_id=student_id, type="task_extraction", status=JobStatus.RUNNING, created_at=NOW, updated_at=NOW)
        session.add(job)
        session.commit()
        job_id = job.id

    clock.now = NOW + timedelta(minutes=14)  # past JOB_STALE_MINUTES (10), within the AI's 10 min + 5
    assert api.get(f"{JOBS}/{job_id}", headers=ada).json()["status"] == "running"
    clock.now = NOW + timedelta(minutes=15)
    finished = api.get(f"{JOBS}/{job_id}", headers=ada).json()
    assert (finished["status"], finished["error_message"]) == ("failed", EXTRACTION_FAILED)


# --- MCP list_documents ------------------------------------------------------------


def test_mcp_lists_only_the_students_own_document_metadata(
    api: TestClient, ada: dict[str, str], bob: dict[str, str], engine: Engine, clock: Clock
) -> None:
    ready = add_document(engine, "ada@uni.edu", name="lecture.pdf", pages=10)
    an_hour_ago = datetime.now(timezone.utc) - timedelta(hours=1)
    stuck = add_document(
        engine, "ada@uni.edu", DocumentStatus.PROCESSING, uploaded_at=an_hour_ago, started_at=an_hour_ago
    )
    add_document(engine, "bob@uni.edu", name="bobs.pdf")

    listed = call(api, me(api, ada), "list_documents")

    assert listed["total"] == 2
    by_id = {d["id"]: d for d in listed["documents"]}
    assert set(by_id) == {ready, stuck}
    assert set(by_id[ready]) == {"id", "filename", "content_type", "status", "page_count", "uploaded_at"}
    assert by_id[ready]["status"] == "ready" and by_id[ready]["page_count"] == 10
    assert by_id[stuck]["status"] == "failed"  # processing too long, as the REST API reports it

    only_ready = call(api, me(api, ada), "list_documents", status="ready")
    assert [d["id"] for d in only_ready["documents"]] == [ready]


# --- Unit checks ---------------------------------------------------------------------


def test_detect_type_reads_the_first_bytes(tmp_path: Path) -> None:
    cases = {
        PDF: pdf_bytes(), PNG: png_bytes(), JPEG: jpeg_bytes(), DOCX: docx_bytes(), XLSX: xlsx_bytes(),
        None: b"GIF89a....",
    }
    for expected, content in cases.items():
        path = tmp_path / "f"
        path.write_bytes(content)
        assert detect_type(path, MAX_UNPACKED) == expected


def test_image_pixels_reads_png_and_jpeg_headers(tmp_path: Path) -> None:
    png = tmp_path / "a.png"
    png.write_bytes(png_bytes(640, 480))
    jpeg = tmp_path / "a.jpg"
    jpeg.write_bytes(jpeg_bytes(1920, 1080))

    assert image_pixels(png, PNG) == 640 * 480
    assert image_pixels(jpeg, JPEG) == 1920 * 1080


def test_outside_tests_documents_are_processed_in_a_background_thread(
    api: TestClient, ada: dict[str, str]
) -> None:
    api.app.state.documents.inline = False  # type: ignore[attr-defined]
    document = uploaded(api, ada)

    deadline = time.monotonic() + 10
    while get_doc(api, ada, document["id"])["status"] == "processing" and time.monotonic() < deadline:
        time.sleep(0.02)
    assert get_doc(api, ada, document["id"])["status"] == "ready"


def test_clean_citations_keeps_only_the_documents_sent() -> None:
    sent = SourceDocument(uuid.uuid4(), "sent.pdf", 4)
    raw = [
        {"document_id": str(sent.id), "page": 4, "excerpt": "kept"},
        {"document_id": str(uuid.uuid4()), "page": 1, "excerpt": "not sent"},
        {"document_id": str(sent.id), "source": "web", "url": "https://x.org", "excerpt": "web"},
        {"document_id": str(sent.id), "source": "document", "page": 5, "excerpt": "page too high"},
    ]

    cleaned = clean_citations(raw, [sent])

    assert [(c.excerpt, c.page, c.document_name) for c in cleaned] == [
        ("kept", 4, "sent.pdf"), ("page too high", None, "sent.pdf"),
    ]
    assert clean_citations(raw, []) == []
    assert clean_citations({"not": "a list"}, [sent]) == []


def test_parse_answer_needs_text_and_a_citation_to_count_as_answered() -> None:
    sent = SourceDocument(uuid.uuid4(), "sent.pdf", None)
    cited = [{"document_id": str(sent.id), "excerpt": "e"}]

    assert parse_answer({"status": "answered", "answer": "A", "citations": cited}, [sent]).status == "answered"
    for body in (
        {"status": "answered", "answer": "A", "citations": []},
        {"status": "answered", "answer": "A", "citations": [{"document_id": str(uuid.uuid4()), "excerpt": "e"}]},
        {"status": "answered", "answer": " ", "citations": cited},
        {"status": "insufficient_evidence", "answer": "A", "citations": cited},
    ):
        answer = parse_answer(body, [sent])
        assert (answer.status, answer.answer, answer.citations) == (INSUFFICIENT_EVIDENCE, None, [])


def test_chat_drops_citations_of_a_document_deleted_while_the_ai_answered(
    api: TestClient, ada: dict[str, str], engine: Engine, fake_ai: FakeAIService
) -> None:
    kept = add_document(engine, "ada@uni.edu", name="kept.pdf")
    gone = add_document(engine, "ada@uni.edu", name="gone.pdf")

    def delete_one() -> None:
        with Session(engine) as session:
            session.delete(session.get(Document, uuid.UUID(gone)))
            session.commit()

    fake_ai.on_request = delete_one
    fake_ai.routes[("POST", AI_CHAT)] = (200, {"content": "A", "citations": [citation(gone), citation(kept)]})

    reply = api.post(CHAT, json={"message": "Q"}, headers=ada).json()["reply"]

    assert [c["document_name"] for c in reply["citations"]] == ["kept.pdf"]


def test_a_docx_with_pdf_marker_bytes_near_its_start_is_still_a_docx(api: TestClient, ada: dict[str, str]) -> None:
    content = zip_bytes({"word/%PDF-notes.xml": b"x", "word/document.xml": b"<w:document/>"})

    document = uploaded(api, ada, content=content, kind=DOCX)

    assert get_doc(api, ada, document["id"])["status"] == "ready"


def test_the_processor_thread_survives_an_unexpected_error(
    api: TestClient, ada: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    processor = api.app.state.documents  # type: ignore[attr-defined]
    real_process = processor.process
    second_queued = threading.Event()
    second_done = threading.Event()
    calls = 0

    def first_one_escapes(document_id: uuid.UUID) -> None:
        # As when the database is down while a failure is recorded.
        nonlocal calls
        calls += 1
        if calls == 1:
            second_queued.wait(5)
            raise RuntimeError("database down")
        try:
            real_process(document_id)
        finally:
            second_done.set()

    monkeypatch.setattr(processor, "process", first_one_escapes)
    processor.inline = False

    broken = uploaded(api, ada)
    fine = uploaded(api, ada)  # queued while the thread is busy, so it isn't restarted
    second_queued.set()
    # Wait without reading: on SQLite the tests share one connection, so a
    # request while the processor writes could undo the processor's update.
    assert second_done.wait(10), "the processor thread didn't take the next document"

    assert get_doc(api, ada, fine["id"])["status"] == "ready"
    assert get_doc(api, ada, broken["id"])["status"] == "processing"  # until reported stale


def ai_deletes(fake_ai: FakeAIService) -> list[str]:
    return [r.url.path for r in fake_ai.requests if r.method == "DELETE"]


def test_chunks_of_a_docx_over_the_page_limit_are_deleted(
    api: TestClient, ada: dict[str, str], engine: Engine, fake_ai: FakeAIService
) -> None:
    fake_ai.routes[("POST", AI_DOCS)] = (200, {"page_count": MAX_PAGES + 1})
    document = uploaded(api, ada, content=docx_bytes(), kind=DOCX)

    assert get_doc(api, ada, document["id"])["status"] == "failed"
    assert ai_deletes(fake_ai) == [f"{AI_DOCS}/{document['id']}"]
    assert rows(engine, PendingDocumentDeletion) == []


def test_chunks_of_a_late_ai_answer_are_deleted(
    api: TestClient, ada: dict[str, str], fake_ai: FakeAIService, clock: Clock
) -> None:
    def time_passes() -> None:
        clock.now = NOW + timedelta(minutes=16)

    fake_ai.on_request = time_passes
    document = uploaded(api, ada)

    assert get_doc(api, ada, document["id"])["status"] == "failed"
    assert ai_deletes(fake_ai) == [f"{AI_DOCS}/{document['id']}"]


def test_after_an_ai_timeout_its_chunks_are_deleted_once_it_answers_again(
    api: TestClient, ada: dict[str, str], engine: Engine, fake_ai: FakeAIService, clock: Clock
) -> None:
    fake_ai.routes[("POST", AI_DOCS)] = (504, {"detail": "timeout"})
    fake_ai.routes[("DELETE", AI_DOCS + "/")] = (503, None)
    document = uploaded(api, ada)

    assert get_doc(api, ada, document["id"])["error_message"] == PROCESSING_FAILED
    assert len(rows(engine, PendingDocumentDeletion)) == 1

    fake_ai.routes[("DELETE", AI_DOCS + "/")] = (204, None)
    open_session = api.app.state.open_session  # type: ignore[attr-defined]
    assert retry_deletions(open_session, api.app.state.ai_client, clock) == 0  # type: ignore[attr-defined]


def test_a_file_the_ai_rejects_isnt_deleted_there(
    api: TestClient, ada: dict[str, str], fake_ai: FakeAIService
) -> None:
    fake_ai.routes[("POST", AI_DOCS)] = (422, {"error_message": "No text."})
    uploaded(api, ada)

    assert ai_deletes(fake_ai) == []
