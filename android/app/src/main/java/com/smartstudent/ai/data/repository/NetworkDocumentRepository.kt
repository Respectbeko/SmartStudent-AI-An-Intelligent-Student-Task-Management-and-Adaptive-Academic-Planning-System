package com.smartstudent.ai.data.repository

import com.smartstudent.ai.data.AppException
import com.smartstudent.ai.data.remote.NetworkModule
import com.smartstudent.ai.data.remote.api.DocumentApi
import com.smartstudent.ai.data.remote.apiCall
import com.smartstudent.ai.data.remote.dto.AskRequest
import com.smartstudent.ai.data.remote.toDomain
import com.smartstudent.ai.domain.model.AcademicAnswer
import com.smartstudent.ai.domain.model.Document
import com.smartstudent.ai.domain.model.DocumentUpload
import kotlinx.serialization.json.Json
import okhttp3.MediaType
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.RequestBody
import okio.BufferedSink
import okio.source
import retrofit2.HttpException
import java.io.IOException
import java.time.ZoneId

/** Documents through the backend (contract "Documents and academic assistant"). Every failure is an [AppException]. */
class NetworkDocumentRepository(
    private val api: DocumentApi,
    private val json: Json = NetworkModule.json,
    private val zoneProvider: () -> ZoneId = ZoneId::systemDefault,
) : DocumentRepository {

    override suspend fun getDocuments(): List<Document> {
        val zone = zoneProvider()
        // Newest first, as the contract says; a backend that sorts differently shouldn't reorder the screen.
        return apiCall(json) { api.getDocuments().map { it.toDomain(zone) }.distinctBy { it.id }.sortedByDescending { it.uploadedAt } }
    }

    override suspend fun getDocument(id: String): Document {
        val zone = zoneProvider()
        return apiCall(json) { api.getDocument(id).toDomain(zone) }
    }

    override suspend fun upload(file: DocumentUpload): Document {
        // The app only uploads supported types; uploadProblem() is checked before this is called.
        val mimeType = file.mimeType ?: throw AppException.Server(code = 415)
        val part = MultipartBody.Part.createFormData("file", file.filename, UploadBody(file, mimeType.toMediaType()))
        val zone = zoneProvider()
        return apiCall(json) { api.upload(part).toDomain(zone) }
    }

    override suspend fun deleteDocument(id: String) {
        try {
            apiCall(json) {
                // Response<Unit> doesn't throw on error codes by itself.
                val response = api.deleteDocument(id)
                if (!response.isSuccessful) throw HttpException(response)
            }
        } catch (_: AppException.NotFound) {
            // Already gone (deleted elsewhere, or a retried delete that went through).
        }
    }
}

/** Questions to the backend's academic assistant (`POST assistant/ask`). */
class NetworkAcademicAssistantRepository(
    private val api: DocumentApi,
    private val json: Json = NetworkModule.json,
) : AcademicAssistantRepository {
    override suspend fun ask(question: String, documentIds: List<String>?): AcademicAnswer =
        apiCall(json) { api.ask(AskRequest(question = question, documentIds = documentIds)).toDomain() }
}

/**
 * Streams the picked file into the request, so a 10 MB file is never held in memory. The length is left unknown
 * (chunked), because some file providers report a stale size and a declared length that doesn't match fails the whole
 * upload; the backend counts the bytes itself and answers `413` above 10 MB.
 */
private class UploadBody(private val file: DocumentUpload, private val mediaType: MediaType) : RequestBody() {
    override fun contentType(): MediaType = mediaType
    override fun contentLength(): Long = -1

    // One-shot: the debug logging interceptor would otherwise read the whole file a second time into memory to log it.
    // It also means OkHttp doesn't resend it on its own; the student uploads again instead.
    override fun isOneShot(): Boolean = true

    override fun writeTo(sink: BufferedSink) {
        // OkHttp runs this on its own thread and only reports IOExceptions back to the call; anything else (a file
        // provider that revoked access throws SecurityException, opening or reading) would crash the app.
        try {
            file.open().source().use { sink.writeAll(it) }
        } catch (e: IOException) {
            throw e
        } catch (e: RuntimeException) {
            throw IOException("Can't read the picked file", e)
        }
    }
}
