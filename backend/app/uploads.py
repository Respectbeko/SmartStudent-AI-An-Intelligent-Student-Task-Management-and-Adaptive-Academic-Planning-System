"""Checks for uploaded documents (contract "Backend decisions (Sprint 4)", 2 and 4).

- `read_upload` reads the multipart body in pieces and stops at the size limit
  (`413`), whatever `Content-Length` says, so a huge upload never fills the disk.
- `detect_type` finds the real type from the file's first bytes: PDF, PNG and
  JPEG by their signatures, DOCX and XLSX as ZIP files with `word/document.xml`
  or `xl/workbook.xml`. It must match the part's `Content-Type` (else `415`).
  A DOCX or XLSX that unpacks to more than MAX_UNPACKED_BYTES is `415` too.
- `clean_filename` keeps the last path part without control characters.
- `pdf_page_count` and `image_pixels` are the cheap checks done before the
  file goes to the AI service.

Nothing here trusts the uploaded file: every reader is bounded and every
failure becomes a student-readable message.
"""

import logging
import struct
import unicodedata
import zipfile
from collections.abc import AsyncGenerator
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from fastapi import HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

logger = logging.getLogger(__name__)

PDF = "application/pdf"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
PNG = "image/png"
JPEG = "image/jpeg"
SUPPORTED_TYPES = (PDF, DOCX, XLSX, PNG, JPEG)
IMAGE_TYPES = (PNG, JPEG)

FILENAME_MAX = 255
FILENAME_FALLBACK = "document"
# Room for the multipart boundaries and part headers around the file itself.
MULTIPART_OVERHEAD = 64 * 1024
# A ZIP with more entries than this isn't a document a student wrote.
ZIP_ENTRIES_MAX = 10_000

TOO_LARGE = "This file is larger than 10 MB. Choose a smaller file."
UNSUPPORTED = "This file type isn't supported. Upload a PDF, Word (DOCX), Excel (XLSX), PNG or JPEG file."
TYPE_MISMATCH = "This file's content doesn't match its type, so it can't be uploaded."
UNPACKS_TOO_LARGE = "This file is too large once unpacked, so it can't be read."
NOT_AN_UPLOAD = "The upload isn't a valid file upload. Choose the file again."


def _file_missing() -> RequestValidationError:
    # The usual 422 shape, so the app shows "File is required." like any other field.
    return RequestValidationError([{"type": "missing", "loc": ("body", "file"), "msg": "Field required"}])


@dataclass
class Upload:
    """The uploaded file, spooled to a temporary file (closed by the caller)."""

    file: UploadFile
    filename: str  # as sent; clean it with clean_filename
    content_type: str  # the part's type, lower case, without parameters
    size: int


async def read_upload(request: Request, max_bytes: int) -> Upload:
    """The single part named `file` of a multipart body. `413` as soon as more
    than `max_bytes` (plus multipart overhead) arrive; `422` without a file."""
    content_type = request.headers.get("content-type", "")
    if not content_type.lower().startswith("multipart/form-data"):
        raise _file_missing()

    limit = max_bytes + MULTIPART_OVERHEAD

    async def limited() -> AsyncGenerator[bytes, None]:
        received = 0
        async for chunk in request.stream():
            received += len(chunk)
            if received > limit:
                raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, detail=TOO_LARGE)
            yield chunk

    parser = MultiPartParser(request.headers, limited(), max_files=1, max_fields=10)
    try:
        form = await parser.parse()
    except MultiPartException:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=NOT_AN_UPLOAD) from None

    part = form.get("file")
    for key, value in form.multi_items():
        if key != "file" and isinstance(value, UploadFile):
            await value.close()
    if not isinstance(part, UploadFile):
        raise _file_missing()
    size = part.size if part.size is not None else _size_of(part.file)
    if size > max_bytes:
        await part.close()
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, detail=TOO_LARGE)
    part_type = (part.content_type or "").split(";", 1)[0].strip().lower()
    return Upload(file=part, filename=part.filename or "", content_type=part_type, size=size)


def _size_of(file: BinaryIO) -> int:
    file.seek(0, 2)
    size = file.tell()
    file.seek(0)
    return size


def clean_filename(raw: str) -> str:
    """The last path part, without control characters, at most 255 characters."""
    name = raw.replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join(ch for ch in name if unicodedata.category(ch) not in ("Cc", "Cf"))
    name = " ".join(name.split())[:FILENAME_MAX].strip()
    if name in ("", ".", ".."):
        return FILENAME_FALLBACK
    return name


class UnpacksTooLarge(Exception):
    """A ZIP-based file that would unpack to more than the limit."""


def detect_type(path: Path, max_unpacked_bytes: int) -> str | None:
    """The file's real MIME type, or None if it isn't a supported type.
    Raises UnpacksTooLarge for a DOCX/XLSX that unpacks too large."""
    with path.open("rb") as file:
        head = file.read(1024)
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return PNG
    if head.startswith(b"\xff\xd8\xff"):
        return JPEG
    # Before the PDF check: a DOCX/XLSX may hold "%PDF-" in its first bytes
    # (an entry's name or data), and a ZIP is never a PDF.
    if head.startswith(b"PK\x03\x04"):
        return _office_type(path, max_unpacked_bytes)
    # PDF readers accept the header anywhere in the first 1024 bytes.
    if b"%PDF-" in head:
        return PDF
    return None


def _office_type(path: Path, max_unpacked_bytes: int) -> str | None:
    try:
        with zipfile.ZipFile(path) as archive:
            entries = archive.infolist()
            if len(entries) > ZIP_ENTRIES_MAX:
                raise UnpacksTooLarge()
            # The sizes in the ZIP's directory; a file lying about them fails
            # when it is unpacked (zipfile checks), never silently grows.
            if sum(entry.file_size for entry in entries) > max_unpacked_bytes:
                raise UnpacksTooLarge()
            names = {entry.filename for entry in entries}
    except (zipfile.BadZipFile, OSError, ValueError, NotImplementedError):
        return None
    if "word/document.xml" in names:
        return DOCX
    if "xl/workbook.xml" in names:
        return XLSX
    return None


# --- Cheap checks before processing ------------------------------------------


class UnreadableFile(Exception):
    """The file can't be read. `str(error)` is safe to show to the student."""


PDF_UNREADABLE = "This PDF couldn't be read. It may be damaged; try exporting it again."
PDF_PASSWORD = "This PDF is password-protected. Remove the password and upload it again."
IMAGE_UNREADABLE = "This image couldn't be read. It may be damaged; try another copy."


def pdf_page_count(path: Path) -> int:
    """The number of pages. Raises UnreadableFile for a damaged or password-protected PDF."""
    # Imported here: only document processing needs pypdf.
    from pypdf import PdfReader
    from pypdf.errors import FileNotDecryptedError

    try:
        reader = PdfReader(path)
        if reader.is_encrypted:
            # Many PDFs are "encrypted" with an empty password and open anywhere.
            try:
                if not reader.decrypt(""):
                    raise UnreadableFile(PDF_PASSWORD)
            except (FileNotDecryptedError, NotImplementedError):
                raise UnreadableFile(PDF_PASSWORD) from None
        return len(reader.pages)
    except UnreadableFile:
        raise
    except Exception as error:  # pypdf raises many kinds for broken files
        logger.info("PDF page count failed: %s", type(error).__name__)
        raise UnreadableFile(PDF_UNREADABLE) from None


# JPEG start-of-frame markers (they hold the image size); not DHT, JPG, DAC.
_JPEG_SOF = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}


def image_pixels(path: Path, content_type: str) -> int:
    """Width × height from the PNG or JPEG header. Raises UnreadableFile."""
    with path.open("rb") as file:
        data = file.read()
    try:
        width, height = _png_size(data) if content_type == PNG else _jpeg_size(data)
    except (struct.error, IndexError, ValueError):
        raise UnreadableFile(IMAGE_UNREADABLE) from None
    if width <= 0 or height <= 0:
        raise UnreadableFile(IMAGE_UNREADABLE)
    return width * height


def _png_size(data: bytes) -> tuple[int, int]:
    if data[12:16] != b"IHDR":
        raise ValueError("no IHDR")
    width, height = struct.unpack(">II", data[16:24])
    return width, height


def _jpeg_size(data: bytes) -> tuple[int, int]:
    index = 2  # after the start-of-image marker
    while index < len(data):
        if data[index] != 0xFF:
            raise ValueError("not a marker")
        while data[index] == 0xFF:  # fill bytes
            index += 1
        marker = data[index]
        index += 1
        if marker == 0x01 or 0xD0 <= marker <= 0xD8:  # markers without a length
            continue
        if marker == 0xD9:  # end of image before a frame
            break
        (length,) = struct.unpack(">H", data[index : index + 2])
        if length < 2:
            raise ValueError("bad segment length")
        if marker in _JPEG_SOF:
            height, width = struct.unpack(">HH", data[index + 3 : index + 7])
            return width, height
        index += length
    raise ValueError("no frame")
