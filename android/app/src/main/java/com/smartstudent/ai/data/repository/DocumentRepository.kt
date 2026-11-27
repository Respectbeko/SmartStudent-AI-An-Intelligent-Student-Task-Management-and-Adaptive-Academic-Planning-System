package com.smartstudent.ai.data.repository

import com.smartstudent.ai.data.AppException
import com.smartstudent.ai.domain.model.AcademicAnswer
import com.smartstudent.ai.domain.model.Document
import com.smartstudent.ai.domain.model.DocumentUpload

/** The student's study documents (Sprint 4). Implementations throw [AppException] on failure. */
interface DocumentRepository {
    /** Newest first. */
    suspend fun getDocuments(): List<Document>

    /** Throws NotFound when the document is gone (deleted, or another student's). */
    suspend fun getDocument(id: String): Document

    /**
     * Uploads [file] and returns the new document, normally still PROCESSING. Throws Server with code `413`
     * (too large) or `415` (unsupported type), and Conflict when the student already has 50 documents.
     */
    suspend fun upload(file: DocumentUpload): Document

    /** Deletes the document and its file. A document that's already gone counts as deleted. */
    suspend fun deleteDocument(id: String)
}

/** Questions about the student's documents, answered by the backend's academic assistant (`assistant/ask`). */
interface AcademicAssistantRepository {
    /**
     * Answers [question] from [documentIds], or from all ready documents when null. Throws NotFound or Conflict when
     * one of [documentIds] is gone or not ready, ServiceUnavailable when the AI can't answer.
     */
    suspend fun ask(question: String, documentIds: List<String>?): AcademicAnswer
}

/**
 * Used while the app runs without the backend (`USE_BACKEND` false). Like the chat, it never invents answers: every
 * question fails with [AppException.ServiceUnavailable].
 */
class UnavailableAcademicAssistantRepository : AcademicAssistantRepository {
    override suspend fun ask(question: String, documentIds: List<String>?): AcademicAnswer =
        throw AppException.ServiceUnavailable()
}
