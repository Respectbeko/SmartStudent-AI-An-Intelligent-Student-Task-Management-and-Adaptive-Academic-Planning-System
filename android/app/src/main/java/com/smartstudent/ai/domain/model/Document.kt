package com.smartstudent.ai.domain.model

import java.io.InputStream
import java.time.LocalDateTime

/**
 * Where a document stands (contract `Document.status`): the AI can use it only when [READY]. [UNKNOWN] is a status
 * this app version doesn't know (a newer backend); such a document isn't polled and can't be chosen for questions.
 */
enum class DocumentStatus { PROCESSING, READY, FAILED, UNKNOWN }

/** What kind of file a document is, from its MIME type. [OTHER] covers a type the backend adds later. */
enum class DocumentKind { PDF, WORD, EXCEL, IMAGE, OTHER }

/** An uploaded study document (Sprint 4, contract `Document`). */
data class Document(
    val id: String,
    val filename: String,
    val kind: DocumentKind,
    val status: DocumentStatus,
    /** Null for spreadsheets and images, and while it isn't known yet. */
    val pageCount: Int? = null,
    /** Student-readable reason when [status] is FAILED. */
    val errorMessage: String? = null,
    /** Local time on this device. */
    val uploadedAt: LocalDateTime,
)

/** Upload types the backend accepts (contract v0.2). The file picker offers only [all]. */
object DocumentMimeTypes {
    const val PDF = "application/pdf"
    const val DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    const val XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    const val PNG = "image/png"
    const val JPEG = "image/jpeg"

    val all: List<String> = listOf(PDF, DOCX, XLSX, PNG, JPEG)
}

/**
 * Upload limits (contract v0.3, initial values; 50 per student from the Sprint 4 backend decisions). The app checks
 * the file size and the document count before uploading; the backend checks them again (`413`, `409`). Pages and
 * image size are checked while processing and end in a FAILED document with an error message.
 */
object DocumentLimits {
    const val MAX_FILE_BYTES: Long = 10L * 1024 * 1024
    const val MAX_PAGES: Int = 100
    const val MAX_IMAGE_MEGAPIXELS: Int = 20
    const val MAX_DOCUMENTS: Int = 50
}

fun documentKindOf(mimeType: String): DocumentKind = when (mimeType.substringBefore(';').trim().lowercase()) {
    DocumentMimeTypes.PDF -> DocumentKind.PDF
    DocumentMimeTypes.DOCX -> DocumentKind.WORD
    DocumentMimeTypes.XLSX -> DocumentKind.EXCEL
    DocumentMimeTypes.PNG, DocumentMimeTypes.JPEG -> DocumentKind.IMAGE
    else -> DocumentKind.OTHER
}

/**
 * The supported MIME type for a file the student picked. Some file providers report no type or a generic one
 * (`application/octet-stream`), so a known extension decides then. Null when the file isn't a supported type.
 */
fun supportedMimeType(reportedType: String?, filename: String): String? {
    val reported = reportedType?.substringBefore(';')?.trim()?.lowercase()
    if (reported != null && reported in DocumentMimeTypes.all) return reported
    // "image/jpg" isn't a registered type, but some apps report it.
    if (reported == "image/jpg") return DocumentMimeTypes.JPEG
    if (reported != null && reported.isNotEmpty() && reported != "application/octet-stream") return null
    return when (filename.substringAfterLast('.', "").lowercase()) {
        "pdf" -> DocumentMimeTypes.PDF
        "docx" -> DocumentMimeTypes.DOCX
        "xlsx" -> DocumentMimeTypes.XLSX
        "png" -> DocumentMimeTypes.PNG
        "jpg", "jpeg" -> DocumentMimeTypes.JPEG
        else -> null
    }
}

/**
 * A file the student picked, ready to upload. [mimeType] is null when the file isn't a supported type. [open] gives
 * a new stream of the file's bytes each time (an upload can be sent again).
 */
class DocumentUpload(
    val filename: String,
    val mimeType: String?,
    val sizeBytes: Long,
    val open: () -> InputStream,
)

/** Why a picked file can't be uploaded, checked before anything is sent. */
enum class UploadProblem { UNSUPPORTED_TYPE, EMPTY, TOO_LARGE }

fun DocumentUpload.uploadProblem(): UploadProblem? = when {
    mimeType == null -> UploadProblem.UNSUPPORTED_TYPE
    sizeBytes <= 0 -> UploadProblem.EMPTY
    sizeBytes > DocumentLimits.MAX_FILE_BYTES -> UploadProblem.TOO_LARGE
    else -> null
}

/** The academic assistant's answer to a question about the student's documents (contract `Answer`). */
sealed interface AcademicAnswer {
    data class Answered(val text: String, val citations: List<Citation>) : AcademicAnswer

    /** The documents don't hold enough to answer. A normal outcome, not an error. */
    data object InsufficientEvidence : AcademicAnswer
}

/** App-side limits for questions; the backend refuses others with `422` (Sprint 4 backend decision 8). */
object AcademicQuestionLimits {
    const val QUESTION_MAX: Int = 2000
    const val COUNTER_THRESHOLD: Int = 1800
}
