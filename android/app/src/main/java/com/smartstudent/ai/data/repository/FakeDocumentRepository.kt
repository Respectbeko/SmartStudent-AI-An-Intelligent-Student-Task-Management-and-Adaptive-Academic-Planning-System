package com.smartstudent.ai.data.repository

import com.smartstudent.ai.data.AppException
import com.smartstudent.ai.domain.model.Document
import com.smartstudent.ai.domain.model.DocumentLimits
import com.smartstudent.ai.domain.model.DocumentStatus
import com.smartstudent.ai.domain.model.DocumentUpload
import com.smartstudent.ai.domain.model.documentKindOf
import com.smartstudent.ai.domain.model.uploadProblem
import kotlinx.coroutines.delay
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import java.time.Clock
import java.time.LocalDateTime

/**
 * In-memory documents until the backend's document endpoints run (USE_BACKEND is false by default). Nothing reads
 * the files: a document reports PROCESSING for [pollsUntilReady] polls of [getDocument], then READY, so the
 * processing state is visible. It refuses uploads like the backend (`413`, `415`, `409` at 50 documents).
 * [latencyMillis] simulates network delay; tests pass 0. Everything is lost when the process ends.
 */
class FakeDocumentRepository(
    private val clock: Clock = Clock.systemDefaultZone(),
    private val latencyMillis: Long = 600,
    private val pollsUntilReady: Int = 2,
) : DocumentRepository {

    private class Entry(var document: Document, var pollsLeft: Int)

    private val lock = Mutex()
    private val entries = mutableListOf<Entry>() // newest first
    private var nextId = 1

    override suspend fun getDocuments(): List<Document> {
        simulateLatency()
        return lock.withLock { entries.map { it.document } }
    }

    override suspend fun getDocument(id: String): Document {
        simulateLatency()
        return lock.withLock {
            val entry = entries.firstOrNull { it.document.id == id } ?: throw AppException.NotFound()
            if (entry.document.status == DocumentStatus.PROCESSING && --entry.pollsLeft <= 0) {
                entry.document = entry.document.copy(status = DocumentStatus.READY)
            }
            entry.document
        }
    }

    override suspend fun upload(file: DocumentUpload): Document {
        simulateLatency()
        if (file.sizeBytes > DocumentLimits.MAX_FILE_BYTES) throw AppException.Server(code = 413)
        val mimeType = file.mimeType
        if (mimeType == null || file.uploadProblem() != null) throw AppException.Server(code = 415)
        return lock.withLock {
            if (entries.size >= DocumentLimits.MAX_DOCUMENTS) {
                throw AppException.Conflict("You have ${DocumentLimits.MAX_DOCUMENTS} documents. Delete one to upload another.")
            }
            val document = Document(
                id = "doc-${nextId++}",
                filename = file.filename,
                kind = documentKindOf(mimeType),
                status = DocumentStatus.PROCESSING,
                uploadedAt = LocalDateTime.now(clock),
            )
            entries.add(0, Entry(document, pollsUntilReady))
            document
        }
    }

    override suspend fun deleteDocument(id: String) {
        simulateLatency()
        lock.withLock { entries.removeAll { it.document.id == id } }
    }

    private suspend fun simulateLatency() {
        if (latencyMillis > 0) delay(latencyMillis)
    }
}
