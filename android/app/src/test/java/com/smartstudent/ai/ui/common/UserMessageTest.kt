package com.smartstudent.ai.ui.common

import com.smartstudent.ai.data.AppException
import org.junit.Assert.assertEquals
import org.junit.Test

class UserMessageTest {

    @Test
    fun `app exceptions map to user messages`() {
        assertEquals(UserMessage.Network, AppException.Network().toUserMessage())
        assertEquals(UserMessage.ServiceUnavailable, AppException.ServiceUnavailable().toUserMessage())
        assertEquals(UserMessage.Text("AI is busy"), AppException.ServiceUnavailable("AI is busy").toUserMessage())
        assertEquals(UserMessage.NotFound, AppException.NotFound().toUserMessage())
        assertEquals(UserMessage.ProposalsExpired, AppException.Expired().toUserMessage())
        assertEquals(UserMessage.Text("Title is too long"), AppException.Server("Title is too long", 422).toUserMessage())
    }

    @Test
    fun `server errors without a message and unknown failures are generic`() {
        assertEquals(UserMessage.Generic, AppException.Server(" ", 500).toUserMessage())
        assertEquals(UserMessage.Generic, IllegalStateException("boom").toUserMessage())
    }

    @Test
    fun `a blank 503 message falls back to the service unavailable text`() {
        assertEquals(UserMessage.ServiceUnavailable, AppException.ServiceUnavailable("").toUserMessage())
        assertEquals(UserMessage.ServiceUnavailable, AppException.ServiceUnavailable("  ").toUserMessage())
    }

    @Test
    fun `auth errors map to their messages`() {
        assertEquals(UserMessage.SessionExpired, AppException.Unauthorized("Token expired").toUserMessage())
        assertEquals(UserMessage.Text("Already exists"), AppException.Conflict("Already exists").toUserMessage())
        assertEquals(UserMessage.Generic, AppException.Conflict(" ").toUserMessage())
    }
}
