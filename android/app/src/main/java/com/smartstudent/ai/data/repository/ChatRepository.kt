package com.smartstudent.ai.data.repository

import com.smartstudent.ai.data.AppException
import com.smartstudent.ai.domain.model.AssistantReply

/** Sends chat messages to the backend, which relays them to the AI layer. Never to an LLM directly. */
interface ChatRepository {
    /** Omit [conversationId] to start a new conversation. */
    suspend fun send(message: String, conversationId: String?): AssistantReply
}

/**
 * Used until the backend chat endpoint exists. It never invents replies: every send fails with
 * [AppException.ServiceUnavailable], so the UI shows the "not connected" state.
 */
class UnavailableChatRepository : ChatRepository {
    override suspend fun send(message: String, conversationId: String?): AssistantReply =
        throw AppException.ServiceUnavailable()
}
