package com.smartstudent.ai.domain.model

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class DocumentRulesTest {

    private fun upload(mimeType: String?, size: Long) = DocumentUpload("notes.pdf", mimeType, size) { error("not opened") }

    @Test
    fun `reported supported types are kept, ignoring case and parameters`() {
        assertEquals(DocumentMimeTypes.PDF, supportedMimeType("application/PDF", "x"))
        assertEquals(DocumentMimeTypes.PNG, supportedMimeType("image/png; charset=binary", "x"))
        assertEquals(DocumentMimeTypes.JPEG, supportedMimeType("image/jpg", "photo"))
    }

    @Test
    fun `a missing or generic type falls back to the extension`() {
        assertEquals(DocumentMimeTypes.DOCX, supportedMimeType(null, "essay.DOCX"))
        assertEquals(DocumentMimeTypes.XLSX, supportedMimeType("application/octet-stream", "grades.xlsx"))
        assertEquals(DocumentMimeTypes.JPEG, supportedMimeType("", "board.jpeg"))
        assertNull(supportedMimeType(null, "notes"))
    }

    @Test
    fun `an unsupported reported type is refused even with a supported extension`() {
        assertNull(supportedMimeType("application/msword", "old.doc"))
        assertNull(supportedMimeType("text/plain", "renamed.pdf"))
    }

    @Test
    fun `upload problems are checked in order type, empty, size`() {
        assertEquals(UploadProblem.UNSUPPORTED_TYPE, upload(null, 0).uploadProblem())
        assertEquals(UploadProblem.EMPTY, upload(DocumentMimeTypes.PDF, 0).uploadProblem())
        assertNull(upload(DocumentMimeTypes.PDF, DocumentLimits.MAX_FILE_BYTES).uploadProblem())
        assertEquals(UploadProblem.TOO_LARGE, upload(DocumentMimeTypes.PDF, DocumentLimits.MAX_FILE_BYTES + 1).uploadProblem())
    }

    @Test
    fun `kinds come from the mime type`() {
        assertEquals(DocumentKind.PDF, documentKindOf("application/pdf"))
        assertEquals(DocumentKind.WORD, documentKindOf(DocumentMimeTypes.DOCX))
        assertEquals(DocumentKind.EXCEL, documentKindOf(DocumentMimeTypes.XLSX))
        assertEquals(DocumentKind.IMAGE, documentKindOf("IMAGE/JPEG"))
        assertEquals(DocumentKind.OTHER, documentKindOf("text/markdown"))
    }
}
