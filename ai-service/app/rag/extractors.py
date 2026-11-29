"""Reading the files a student uploads (Sprint 4, contract decision 4).

The backend checks what is cheap (size, real type, PDF page count) before it
sends a file; this module checks the rest and turns the file into plain text
segments with their citation fields. Whatever can't be read raises
`DocumentParseError`, whose message is one plain sentence under 150
characters, so the backend can show it to the student as the document's
error_message.

Nothing here talks to the network: the file's bytes are already in memory.
"""

import io
import logging
import math
import re
import zipfile
from collections.abc import Callable, Iterator

from app.config import MAX_DOCUMENT_PAGES, MAX_IMAGE_PIXELS
from app.rag.models import ExtractedDocument, ExtractedSegment


logger = logging.getLogger(__name__)

# One plain sentence each, so the backend can show them as-is.
PASSWORD_PROTECTED = (
    "This PDF is password-protected. Please remove the password and "
    "upload it again."
)
TOO_MANY_PAGES = (
    "This document has more than 100 pages. Please split it into smaller "
    "files."
)
NO_READABLE_TEXT = "This file has no readable text."
IMAGE_TOO_LARGE = (
    "This image is larger than 20 megapixels. Please resize it and upload "
    "it again."
)
OCR_UNAVAILABLE = "Image text recognition is not available on this server."
NO_IMAGE_TEXT = "No readable text was found in this image."
CORRUPTED_OR_UNSUPPORTED = (
    "This file is corrupted or unsupported. Please upload a valid PDF, "
    "DOCX, XLSX, PNG, or JPEG file."
)
UNREADABLE_DOCUMENT = (
    "This document could not be identified. Please try uploading it again."
)

# Wall between a readable message and the file's own internals.
MESSAGE_MAX = 150

PDF_TYPE = "application/pdf"
DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
PNG_TYPE = "image/png"
JPEG_TYPE = "image/jpeg"


class DocumentParseError(Exception):
    """A file the service cannot read; the message is student-readable."""


def _reject(message: str) -> DocumentParseError:
    """A rejection whose message is always one short plain sentence."""

    plain = " ".join(message.split())

    if len(plain) >= MESSAGE_MAX:
        plain = plain[: MESSAGE_MAX - 1].rsplit(" ", 1)[0].rstrip(" ,.;:") + "."

    return DocumentParseError(plain)


def normalise_content_type(content_type: str) -> str:
    """`application/pdf; charset=binary` and `APPLICATION/PDF` -> `application/pdf`."""

    return content_type.split(";")[0].strip().lower()


def _clean(text: str) -> str:
    """Text with the spacing a PDF or a cell leaves behind fixed."""

    return " ".join(text.split())


# --- PDF --------------------------------------------------------------------


def _extract_pdf(content: bytes) -> ExtractedDocument:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(content))

    if reader.is_encrypted and reader.decrypt("") == 0:
        raise _reject(PASSWORD_PROTECTED)

    pages = len(reader.pages)

    if pages > MAX_DOCUMENT_PAGES:
        raise _reject(TOO_MANY_PAGES)

    segments = []

    for number, page in enumerate(reader.pages, start=1):
        text = _clean(page.extract_text() or "")

        if text:
            segments.append(
                ExtractedSegment(
                    text=text,
                    page=number,
                    location=f"page {number}",
                    content_type="text",
                )
            )

    if not segments:
        raise _reject(NO_READABLE_TEXT)

    return ExtractedDocument(page_count=pages, segments=segments)


# --- DOCX -------------------------------------------------------------------


def _document_order(document) -> Iterator[tuple[str, object]]:
    """Paragraphs and tables in the order the document really has them."""

    from docx.oxml.ns import qn
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    for child in document.element.body.iterchildren():
        if child.tag == qn("w:p"):
            yield "paragraph", Paragraph(child, document)
        elif child.tag == qn("w:tbl"):
            yield "table", Table(child, document)


def _is_heading(paragraph) -> bool:
    try:
        name = (paragraph.style.name or "").strip().lower()
    except (AttributeError, KeyError):
        return False

    return name.startswith("heading") or name == "title"


def _table_text(table) -> list[str]:
    rows = []

    for row in table.rows:
        cells = [
            _clean(cell.text)
            for cell in row.cells
        ]
        line = " | ".join(cell for cell in cells if cell)

        if line:
            rows.append(line)

    return rows


def _declared_pages(content: bytes) -> int | None:
    """`<Pages>` from docProps/app.xml, when Word wrote a real value."""

    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            xml = archive.read("docProps/app.xml").decode("utf-8", "replace")
    except (KeyError, OSError, zipfile.BadZipFile, ValueError):
        return None

    match = re.search(r"<Pages>\s*(\d+)\s*</Pages>", xml)

    if not match:
        return None

    pages = int(match.group(1))

    return pages if pages > 0 else None


def _extract_docx(content: bytes) -> ExtractedDocument:
    from docx import Document

    document = Document(io.BytesIO(content))

    segments = []
    heading = None
    blocks = 0
    words = 0

    for kind, item in _document_order(document):
        blocks += 1
        fallback = f"paragraph {blocks}"

        if kind == "paragraph":
            text = _clean(item.text)

            if _is_heading(item):
                heading = text or heading
                continue

            if text:
                words += len(text.split())
                segments.append(
                    ExtractedSegment(
                        text=text,
                        page=None,
                        location=heading or fallback,
                        content_type="text",
                        heading=heading,
                    )
                )
            continue

        for line in _table_text(item):
            words += len(line.split())
            segments.append(
                ExtractedSegment(
                    text=line,
                    page=None,
                    location=heading or fallback,
                    content_type="table",
                    heading=heading,
                )
            )

    if not segments:
        raise _reject(NO_READABLE_TEXT)

    pages = _declared_pages(content)
    page_count = pages or max(1, math.ceil(words / 300))

    if page_count > MAX_DOCUMENT_PAGES:
        raise _reject(TOO_MANY_PAGES)

    return ExtractedDocument(page_count=page_count, segments=segments)


# --- XLSX -------------------------------------------------------------------


def _extract_xlsx(content: bytes) -> ExtractedDocument:
    from openpyxl import load_workbook

    workbook = load_workbook(
        io.BytesIO(content),
        read_only=True,
        data_only=True,
    )

    segments = []

    try:
        for worksheet in workbook.worksheets:
            block_rows: list[int] = []
            block_lines: list[str] = []

            for number, row in enumerate(
                worksheet.iter_rows(values_only=True), start=1
            ):
                cells = [_clean(str(value)) for value in row if value]
                line = " | ".join(cell for cell in cells if cell)

                if line:
                    block_rows.append(number)
                    block_lines.append(line)
                    continue

                if block_lines:
                    segments.append(_sheet_segment(worksheet, block_rows, block_lines))
                    block_rows, block_lines = [], []

            if block_lines:
                segments.append(_sheet_segment(worksheet, block_rows, block_lines))
    finally:
        workbook.close()

    if not segments:
        raise _reject(NO_READABLE_TEXT)

    return ExtractedDocument(page_count=None, segments=segments)


def _sheet_segment(worksheet, rows: list[int], lines: list[str]) -> ExtractedSegment:
    """One run of rows in a sheet, so a citation points at a real place."""

    title = worksheet.title or "Sheet"

    return ExtractedSegment(
        text="\n".join(lines),
        page=None,
        location=f"Sheet '{title}', rows {rows[0]}-{rows[-1]}",
        content_type="table",
    )


# --- Images (OCR only in Sprint 4) ------------------------------------------


def _extract_image(content: bytes) -> ExtractedDocument:
    import pytesseract
    from PIL import Image

    image = Image.open(io.BytesIO(content))
    width, height = image.size

    if width * height > MAX_IMAGE_PIXELS:
        raise _reject(IMAGE_TOO_LARGE)

    try:
        text = pytesseract.image_to_string(image)
    except pytesseract.TesseractNotFoundError:
        raise _reject(OCR_UNAVAILABLE) from None

    plain = _clean(text or "")

    if not plain:
        raise _reject(NO_IMAGE_TEXT)

    return ExtractedDocument(
        page_count=None,
        segments=[
            ExtractedSegment(
                text=plain,
                page=None,
                location="OCR text",
                content_type="ocr",
            )
        ],
    )


_HANDLERS: dict[str, Callable[[bytes], ExtractedDocument]] = {
    PDF_TYPE: _extract_pdf,
    DOCX_TYPE: _extract_docx,
    XLSX_TYPE: _extract_xlsx,
    PNG_TYPE: _extract_image,
    JPEG_TYPE: _extract_image,
}


def extract_document(
    content: bytes,
    content_type: str,
) -> ExtractedDocument:
    """Read `content` into text segments, or raise a student-readable error."""

    kind = normalise_content_type(content_type)
    handler = _HANDLERS.get(kind)

    if handler is None:
        raise _reject(CORRUPTED_OR_UNSUPPORTED)

    try:
        return handler(content)
    except DocumentParseError:
        raise
    except Exception as error:
        # The file's own error can name internals or paths; only its type is
        # logged, and the student sees the same sentence for any bad file.
        logger.warning(
            "Document extraction failed (%s).",
            type(error).__name__,
        )
        raise _reject(CORRUPTED_OR_UNSUPPORTED) from error