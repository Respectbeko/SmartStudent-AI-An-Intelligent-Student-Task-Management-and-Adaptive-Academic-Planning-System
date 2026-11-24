package com.smartstudent.ai.data.repository

import com.smartstudent.ai.data.AppException
import com.smartstudent.ai.domain.model.AssistantReply

/** Sends chat messages to the backend, which relays them to the AI layer. Never to an LLM directly. */
interface ChatRepository {
    /**
     * Omit [conversationId] to start a new conversation. [clientMessageId] is the app's id for this message; a retry
     * sends the same id, so a backend that already answered the first attempt can return that reply instead of a second one.
     */
    suspend fun send(message: String, conversationId: String?, clientMessageId: String): AssistantReply
}

/**
 * Used while the app runs without the backend (`USE_BACKEND` false). It never invents replies: every send fails with
 * [AppException.ServiceUnavailable], so the UI shows the "not connected" state.
 */
class UnavailableChatRepository : ChatRepository {
    override suspend fun send(message: String, conversationId: String?, clientMessageId: String): AssistantReply =
        throw AppException.ServiceUnavailable()
}
