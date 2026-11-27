package com.smartstudent.ai.testing

import com.smartstudent.ai.data.repository.AcademicAssistantRepository
import com.smartstudent.ai.data.repository.DocumentRepository
import com.smartstudent.ai.domain.model.AcademicAnswer
import com.smartstudent.ai.domain.model.Document
import com.smartstudent.ai.domain.model.DocumentUpload

/** A [DocumentRepository] whose operations are lambdas; anything a test doesn't set fails loudly. */
class StubDocumentRepository(
    private val list: suspend () -> List<Document> = { emptyList() },
    private val get: suspend (String) -> Document = { unexpected("getDocument") },
    private val upload: suspend (DocumentUpload) -> Document = { unexpected("upload") },
    private val delete: suspend (String) -> Unit = { unexpected("deleteDocument") },
) : DocumentRepository {
    override suspend fun getDocuments(): List<Document> = list()
    override suspend fun getDocument(id: String): Document = get(id)
    override suspend fun upload(file: DocumentUpload): Document = upload.invoke(file)
    override suspend fun deleteDocument(id: String) = delete(id)
}

/** An [AcademicAssistantRepository] whose answer is a lambda. */
class StubAcademicAssistantRepository(
    private val ask: suspend (String, List<String>?) -> AcademicAnswer = { _, _ -> unexpected("ask") },
) : AcademicAssistantRepository {
    override suspend fun ask(question: String, documentIds: List<String>?): AcademicAnswer = ask.invoke(question, documentIds)
}

private fun unexpected(name: String): Nothing = throw AssertionError("$name was not expected in this test")
