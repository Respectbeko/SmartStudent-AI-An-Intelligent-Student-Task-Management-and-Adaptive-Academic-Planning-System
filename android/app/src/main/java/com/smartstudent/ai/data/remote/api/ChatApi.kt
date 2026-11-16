package com.smartstudent.ai.data.remote.api

import com.smartstudent.ai.data.remote.dto.ChatMessageDto
import com.smartstudent.ai.data.remote.dto.ChatSendRequest
import com.smartstudent.ai.data.remote.dto.ChatSendResponse
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.POST
import retrofit2.http.Path

/** Sprint 2. The backend forwards messages to Person Z's LLM layer; the app never calls an LLM directly. */
interface ChatApi {
    @POST("chat/messages")
    suspend fun sendMessage(@Body request: ChatSendRequest): ChatSendResponse

    /** Oldest first. */
    @GET("chat/conversations/{id}/messages")
    suspend fun getMessages(@Path("id") conversationId: String): List<ChatMessageDto>
}
