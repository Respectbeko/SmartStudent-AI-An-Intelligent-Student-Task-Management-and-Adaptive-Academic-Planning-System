package com.smartstudent.ai.data.repository

import com.smartstudent.ai.data.AppException
import com.smartstudent.ai.data.remote.NetworkModule
import com.smartstudent.ai.data.remote.api.ChatApi
import com.smartstudent.ai.data.remote.apiCall
import com.smartstudent.ai.data.remote.dto.ChatRoleDto
import com.smartstudent.ai.data.remote.dto.ChatSendRequest
import com.smartstudent.ai.data.remote.toDomain
import com.smartstudent.ai.domain.model.AssistantReply
import kotlinx.serialization.json.Json
import java.time.ZoneId

/**
 * Chat through Person J's backend (`chat/messages`, contract v0.3.1), which relays to the AI layer.
 * Every failure is an [AppException]: `503` (the AI didn't answer in time) is [AppException.ServiceUnavailable],
 * and a `422` (e.g. a message the backend finds too long) is [AppException.Server] with the backend's text.
 *
 * Proposed tasks in a reply are only proposals; they're saved through [TaskRepository.confirmProposals].
 */
class NetworkChatRepository(
    private val api: ChatApi,
    private val json: Json = NetworkModule.json,
    private val zoneProvider: () -> ZoneId = ZoneId::systemDefault,
) : ChatRepository {

    override suspend fun send(message: String, conversationId: String?, clientMessageId: String): AssistantReply {
        val zone = zoneProvider()
        return apiCall(json) {
            val response = api.sendMessage(
                ChatSendRequest(message = message, conversationId = conversationId, clientMessageId = clientMessageId),
            )
            // The reply must be the assistant's; anything else would show the student's own words as the AI's answer.
            if (response.reply.role != ChatRoleDto.ASSISTANT) throw AppException.Server()
            // A blank conversation id would be sent back with the next message, which the backend can't know (404),
            // so every second message would end the conversation.
            if (response.conversationId.isBlank()) throw AppException.Server()
            // A reply with no text and no proposals would show as nothing at all.
            if (response.reply.content.isBlank() && response.reply.proposedTasks.isEmpty()) throw AppException.Server()
            response.toDomain(zone)
        }
    }
}
