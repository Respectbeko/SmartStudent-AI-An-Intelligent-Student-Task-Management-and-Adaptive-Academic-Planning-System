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
    /** v0.2: sources when an assistant reply relies on the student's documents. */
    val citations: List<CitationDto> = emptyList(),
    /** v0.2: tasks the AI found in the conversation, waiting for the student to confirm. */
    @SerialName("proposed_tasks") val proposedTasks: List<ProposedTaskDto> = emptyList(),
)

/** Body of `POST /chat/messages`. Omit [conversationId] to start a new conversation. */
@Serializable
data class ChatSendRequest(
    val message: String,
    @SerialName("conversation_id") val conversationId: String? = null,
    /** v0.3: restrict document context to these documents; null means all of the student's ready documents. */
    @SerialName("document_ids") val documentIds: List<String>? = null,
    /**
     * v0.4 proposal: the app's id for this message, the same on every retry, so the backend can recognise a repeat
     * (e.g. after a timeout) and return the reply it already gave instead of asking the AI again.
     */
    @SerialName("client_message_id") val clientMessageId: String? = null,
)

@Serializable
data class ChatSendResponse(
    @SerialName("conversation_id") val conversationId: String,
    val reply: ChatMessageDto,
)
