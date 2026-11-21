package com.smartstudent.ai.data.remote.dto

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
enum class DocumentStatusDto {
    @SerialName("processing") PROCESSING,
    @SerialName("ready") READY,
    @SerialName("failed") FAILED,
}

/** Upload types the backend accepts (contract v0.2). Use [all] for the file picker's MIME filter. */
object DocumentMimeTypes {
    const val PDF = "application/pdf"
    const val DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    const val XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    const val PNG = "image/png"
    const val JPEG = "image/jpeg"

    val all: List<String> = listOf(PDF, DOCX, XLSX, PNG, JPEG)
}

/**
 * v0.3 upload limits (initial values, still to be tested). The app checks [MAX_FILE_BYTES] before
 * uploading; the backend returns 413 above it. Page and resolution limits are checked during
 * processing and end in a FAILED document with an error message.
 */
object DocumentLimits {
    const val MAX_FILE_BYTES: Long = 10L * 1024 * 1024
    const val MAX_PAGES: Int = 100
    const val MAX_IMAGE_MEGAPIXELS: Int = 20
}

@Serializable
data class DocumentDto(
    val id: String,
    val filename: String,
    /** One of [DocumentMimeTypes]. A plain string, so a newly supported type never breaks decoding. */
    @SerialName("content_type") val contentType: String,
    val status: DocumentStatusDto,
    /** Null for XLSX and images. */
    @SerialName("page_count") val pageCount: Int? = null,
    /** User-facing reason when [status] is FAILED, e.g. "The PDF is password-protected." */
    @SerialName("error_message") val errorMessage: String? = null,
    @SerialName("uploaded_at") val uploadedAt: String,
)

/** Body of `POST /assistant/ask`. */
@Serializable
data class AskRequest(
    val question: String,
    /** Restrict retrieval to these documents; null means all of the user's ready documents. */
    @SerialName("document_ids") val documentIds: List<String>? = null,
)

@Serializable
enum class AnswerStatusDto {
    @SerialName("answered") ANSWERED,
    /** The retrieved sources don't support an answer; [AnswerDto.answer] is null. */
    @SerialName("insufficient_evidence") INSUFFICIENT_EVIDENCE,
}

@Serializable
data class CitationDto(
    @SerialName("document_id") val documentId: String,
    @SerialName("document_name") val documentName: String,
    /** 1-based page for PDF and DOCX; null when pages don't apply. */
    val page: Int? = null,
    /** v0.2: human-readable position when [page] doesn't apply, e.g. "Sheet 'Grades', rows 4–9". */
    val location: String? = null,
    /** The quoted passage the answer relies on. */
    val excerpt: String,
)

@Serializable
data class AnswerDto(
    val status: AnswerStatusDto,
    val answer: String? = null,
    val citations: List<CitationDto> = emptyList(),
)
