package com.smartstudent.ai.data.remote

import com.smartstudent.ai.data.remote.dto.AnswerDto
import com.smartstudent.ai.data.remote.dto.AnswerStatusDto
import com.smartstudent.ai.data.remote.dto.DocumentDto
import com.smartstudent.ai.data.remote.dto.DocumentStatusDto
import com.smartstudent.ai.domain.model.AcademicAnswer
import com.smartstudent.ai.domain.model.Document
import com.smartstudent.ai.domain.model.DocumentStatus
import com.smartstudent.ai.domain.model.documentKindOf
import kotlinx.serialization.SerializationException
import java.time.ZoneId

fun DocumentDto.toDomain(zone: ZoneId = ZoneId.systemDefault()): Document {
    // The list is keyed by id, so a blank one breaks the contract.
    if (id.isBlank()) throw SerializationException("Document without an id")
    return Document(
        id = id,
        filename = filename.ifBlank { "document" },
        kind = documentKindOf(contentType),
        status = status.toDomain(),
        // Only a positive count means anything; 0 or less is shown as "unknown".
        pageCount = pageCount?.takeIf { it > 0 },
        errorMessage = errorMessage?.takeIf { it.isNotBlank() },
        uploadedAt = parseInstantToLocal(uploadedAt, zone),
    )
}

fun DocumentStatusDto.toDomain(): DocumentStatus = when (this) {
    DocumentStatusDto.PROCESSING -> DocumentStatus.PROCESSING
    DocumentStatusDto.READY -> DocumentStatus.READY
    DocumentStatusDto.FAILED -> DocumentStatus.FAILED
    DocumentStatusDto.UNKNOWN -> DocumentStatus.UNKNOWN
}

/** An `answered` reply without answer text counts as insufficient evidence, as the backend does (decision 8). */
fun AnswerDto.toDomain(): AcademicAnswer {
    val text = answer?.trim().orEmpty()
    return if (status == AnswerStatusDto.ANSWERED && text.isNotEmpty()) {
        AcademicAnswer.Answered(text, citations.map { it.toDomain() })
    } else {
        AcademicAnswer.InsufficientEvidence
    }
}
