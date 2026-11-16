package com.smartstudent.ai.data.remote.dto

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
enum class DocumentStatusDto {
    @SerialName("processing") PROCESSING,
    @SerialName("ready") READY,
    @SerialName("failed") FAILED,
}

@Serializable
data class DocumentDto(
    val id: String,
    val filename: String,
    val status: DocumentStatusDto,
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
    val page: Int? = null,
    /** The quoted passage the answer relies on. */
    val excerpt: String,
)

@Serializable
data class AnswerDto(
    val status: AnswerStatusDto,
    val answer: String? = null,
    val citations: List<CitationDto> = emptyList(),
)
