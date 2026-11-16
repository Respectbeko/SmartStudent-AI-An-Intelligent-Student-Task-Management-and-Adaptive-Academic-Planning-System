package com.smartstudent.ai.data.remote.dto

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
enum class ChatRoleDto {
    @SerialName("user") USER,
    @SerialName("assistant") ASSISTANT,
}

@Serializable
data class ChatMessageDto(
    val id: String,
    val role: ChatRoleDto,
    val content: String,
    @SerialName("created_at") val createdAt: String,
)

/** Body of `POST /chat/messages`. Omit [conversationId] to start a new conversation. */
@Serializable
data class ChatSendRequest(
    val message: String,
    @SerialName("conversation_id") val conversationId: String? = null,
)

@Serializable
data class ChatSendResponse(
    @SerialName("conversation_id") val conversationId: String,
    val reply: ChatMessageDto,
)
