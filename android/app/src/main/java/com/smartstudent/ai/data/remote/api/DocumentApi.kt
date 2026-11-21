package com.smartstudent.ai.data.remote.api

import com.smartstudent.ai.data.remote.dto.AnswerDto
import com.smartstudent.ai.data.remote.dto.AskRequest
import com.smartstudent.ai.data.remote.dto.DocumentDto
import okhttp3.MultipartBody
import retrofit2.Response
import retrofit2.http.Body
import retrofit2.http.DELETE
import retrofit2.http.GET
import retrofit2.http.Multipart
import retrofit2.http.POST
import retrofit2.http.Part
import retrofit2.http.Path

/** Sprint 4 (contract proposal): document upload (PDF, DOCX, XLSX, images) and the RAG academic assistant. */
interface DocumentApi {
    /**
     * Multipart upload with a single part named `file`, whose Content-Type is one of
     * [com.smartstudent.ai.data.remote.dto.DocumentMimeTypes]. Returns 202 with the document in
     * PROCESSING; poll [getDocument] until READY or FAILED. 413 if too large, 415 if the type isn't supported.
     */
    @Multipart
    @POST("documents")
    suspend fun upload(@Part file: MultipartBody.Part): DocumentDto

    /** Newest first. */
    @GET("documents")
    suspend fun getDocuments(): List<DocumentDto>

    @GET("documents/{id}")
    suspend fun getDocument(@Path("id") id: String): DocumentDto

    /** Returns 204 No Content. */
    @DELETE("documents/{id}")
    suspend fun deleteDocument(@Path("id") id: String): Response<Unit>

    /** Always 200 when the request is valid; "no answer" is reported via AnswerDto.status. */
    @POST("assistant/ask")
    suspend fun ask(@Body request: AskRequest): AnswerDto
}
