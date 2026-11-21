package com.smartstudent.ai.ui.chat

import androidx.lifecycle.ViewModel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update

data class ChatMessage(val id: Long, val text: String, val fromUser: Boolean)

data class ChatUiState(
    val messages: List<ChatMessage> = emptyList(),
    val input: String = "",
    /** True after a send while no chat backend is wired up. */
    val assistantUnavailable: Boolean = false,
) {
    val canSend: Boolean get() = input.isNotBlank()
}

/**
 * Sprint 1 layout only: messages are kept locally and no reply is generated. Sprint 2 adds a
 * ChatRepository that sends messages to the backend chat endpoint (never to an LLM directly).
 */
class ChatViewModel : ViewModel() {

    private val _uiState = MutableStateFlow(ChatUiState())
    val uiState: StateFlow<ChatUiState> = _uiState.asStateFlow()

    private var nextId = 0L

    fun onInputChange(text: String) {
        _uiState.update { it.copy(input = text) }
    }

    fun send() {
        val text = _uiState.value.input.trim()
        if (text.isEmpty()) return
        val message = ChatMessage(id = nextId++, text = text, fromUser = true)
        _uiState.update {
            it.copy(messages = it.messages + message, input = "", assistantUnavailable = true)
        }
    }
}
