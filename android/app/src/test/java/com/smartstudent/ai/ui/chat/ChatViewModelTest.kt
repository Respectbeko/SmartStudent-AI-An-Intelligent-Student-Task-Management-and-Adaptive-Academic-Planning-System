package com.smartstudent.ai.ui.chat

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ChatViewModelTest {

    @Test
    fun `blank input is not sent`() {
        val viewModel = ChatViewModel()
        viewModel.onInputChange("   ")
        viewModel.send()

        assertTrue(viewModel.uiState.value.messages.isEmpty())
        assertFalse(viewModel.uiState.value.canSend)
    }

    @Test
    fun `sending appends trimmed message, clears input and flags missing backend`() {
        val viewModel = ChatViewModel()
        viewModel.onInputChange("  When is my next deadline?  ")
        viewModel.send()

        val state = viewModel.uiState.value
        assertEquals(listOf("When is my next deadline?"), state.messages.map { it.text })
        assertEquals("", state.input)
        assertTrue(state.assistantUnavailable)
    }
}
