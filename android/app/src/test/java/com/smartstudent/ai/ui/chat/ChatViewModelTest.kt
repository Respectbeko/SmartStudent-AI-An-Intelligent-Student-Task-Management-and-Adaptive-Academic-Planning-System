package com.smartstudent.ai.ui.chat

import com.smartstudent.ai.data.AppException
import com.smartstudent.ai.data.repository.ChatRepository
import com.smartstudent.ai.data.repository.UnavailableChatRepository
import com.smartstudent.ai.domain.model.AssistantReply
import com.smartstudent.ai.domain.model.ConfirmedProposal
import com.smartstudent.ai.domain.model.ProposedTask
import com.smartstudent.ai.domain.model.Task
import com.smartstudent.ai.domain.model.toDraft
import com.smartstudent.ai.testing.MainDispatcherRule
import com.smartstudent.ai.testing.StubTaskRepository
import com.smartstudent.ai.ui.common.UserMessage
import com.smartstudent.ai.ui.tasks.edit.TaskFieldLimits
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import java.time.LocalDate

/** Most chat tests don't touch tasks; confirming proposals in them would fail loudly. */
private fun ChatViewModel(repository: ChatRepository) = ChatViewModel(repository, StubTaskRepository())

class ChatViewModelTest {

    @get:Rule
    val mainDispatcherRule = MainDispatcherRule()

    private class RecordingRepository(
        private val respond: suspend (String, String?) -> AssistantReply,
    ) : ChatRepository {
        val calls = mutableListOf<Pair<String, String?>>()
        val clientMessageIds = mutableListOf<String>()
        override suspend fun send(message: String, conversationId: String?, clientMessageId: String): AssistantReply {
            calls += message to conversationId
            clientMessageIds += clientMessageId
            return respond(message, conversationId)
        }
    }

    private fun reply(id: String, text: String = "Reply $id") = AssistantReply(conversationId = "c1", id = id, text = text)

    private val ChatUiState.outgoing get() = entries.filterIsInstance<ChatEntry.Outgoing>()

    /** The [ChatEntry.key] of the reply with backend id [replyId]; reviews and outcomes are keyed by it. */
    private fun ChatViewModel.keyOf(replyId: String): String =
        uiState.value.entries.filterIsInstance<ChatEntry.Reply>().single { it.reply.id == replyId }.key

    @Test
    fun `blank input is not sent`() {
        val viewModel = ChatViewModel(RecordingRepository { _, _ -> error("not expected") })
        viewModel.onInputChange("   ")
        viewModel.send()

        assertTrue(viewModel.uiState.value.entries.isEmpty())
        assertFalse(viewModel.uiState.value.canSend)
    }

    @Test
    fun `successful send shows the trimmed message and the reply, and continues the conversation`() = runTest {
        var n = 0
        val repository = RecordingRepository { _, _ -> reply("m${n++}") }
        val viewModel = ChatViewModel(repository)

        viewModel.onInputChange("  When is my next deadline?  ")
        viewModel.send()

        val state = viewModel.uiState.value
        assertEquals("", state.input)
        assertEquals(listOf("When is my next deadline?"), state.outgoing.map { it.text })
        assertEquals(Delivery.SENT, state.outgoing.single().delivery)
        assertEquals(reply("m0"), (state.entries.last() as ChatEntry.Reply).reply)
        assertNull(state.error)

        viewModel.onInputChange("Thanks")
        viewModel.send()
        assertEquals(listOf("When is my next deadline?" to null, "Thanks" to "c1"), repository.calls)
    }

    @Test
    fun `while no backend exists, sends fail with ServiceUnavailable and no reply is invented`() = runTest {
        val viewModel = ChatViewModel(UnavailableChatRepository())
        viewModel.onInputChange("Hello")
        viewModel.send()

        val state = viewModel.uiState.value
        assertEquals(Delivery.FAILED, state.outgoing.single().delivery)
        assertTrue(state.entries.none { it is ChatEntry.Reply })
        assertEquals(UserMessage.ServiceUnavailable, state.error)
        assertFalse(state.isSending)
    }

    @Test
    fun `retry resends a failed message`() = runTest {
        var fail = true
        val repository = RecordingRepository { _, _ -> if (fail) throw AppException.Network() else reply("m1") }
        val viewModel = ChatViewModel(repository)
        viewModel.onInputChange("Hello")
        viewModel.send()
        val failed = viewModel.uiState.value.outgoing.single()
        assertEquals(UserMessage.Network, viewModel.uiState.value.error)

        fail = false
        viewModel.retry(failed.localId)

        val state = viewModel.uiState.value
        assertEquals(Delivery.SENT, state.outgoing.single().delivery)
        assertNull(state.error)
        assertEquals(listOf("Hello", "Hello"), repository.calls.map { it.first })
    }

    @Test
    fun `a conversation the backend no longer knows is forgotten, so Retry starts a new one`() = runTest {
        val repository = RecordingRepository { text, conversationId ->
            when {
                text == "Hello" -> reply("m0")
                conversationId == "c1" -> throw AppException.NotFound()
                else -> AssistantReply(conversationId = "c2", id = "m1", text = "New conversation")
            }
        }
        val viewModel = ChatViewModel(repository)
        viewModel.onInputChange("Hello")
        viewModel.send()
        viewModel.onInputChange("And then?")
        viewModel.send()

        val failed = viewModel.uiState.value.outgoing.last()
        assertEquals(Delivery.FAILED, failed.delivery)
        assertEquals(UserMessage.ConversationEnded, viewModel.uiState.value.error)

        viewModel.retry(failed.localId)
        viewModel.onInputChange("Thanks")
        viewModel.send()

        assertEquals(Delivery.SENT, viewModel.uiState.value.outgoing.first { it.localId == failed.localId }.delivery)
        assertNull(viewModel.uiState.value.error)
        assertEquals(
            listOf("Hello" to null, "And then?" to "c1", "And then?" to null, "Thanks" to "c2"),
            repository.calls,
        )
    }

    @Test
    fun `a retried reply from an older conversation doesn't switch the chat away from the current one`() = runTest {
        // A's first attempt times out after the backend started conversation cX. B then starts cY. Retrying A gets
        // A's stored reply back, which still says cX.
        var timeOut = true
        val repository = RecordingRepository { text, _ ->
            when {
                text == "A" && timeOut -> throw AppException.Network()
                text == "A" -> AssistantReply(conversationId = "cX", id = "mA", text = "Stored reply to A")
                text == "B" -> AssistantReply(conversationId = "cY", id = "mB", text = "Reply to B")
                else -> AssistantReply(conversationId = "cY", id = "mC", text = "Reply to C")
            }
        }
        val viewModel = ChatViewModel(repository)
        viewModel.onInputChange("A")
        viewModel.send()
        val failed = viewModel.uiState.value.outgoing.single()
        viewModel.onInputChange("B")
        viewModel.send()

        timeOut = false
        viewModel.retry(failed.localId)
        viewModel.onInputChange("C")
        viewModel.send()

        assertEquals(listOf("A" to null, "B" to null, "A" to "cY", "C" to "cY"), repository.calls)
    }

    @Test
    fun `a 404 on a new conversation means the chat endpoint is missing`() = runTest {
        val viewModel = ChatViewModel(RecordingRepository { _, _ -> throw AppException.NotFound() })
        viewModel.onInputChange("Hello")
        viewModel.send()

        assertEquals(UserMessage.ServiceUnavailable, viewModel.uiState.value.error)
    }

    @Test
    fun `replies with the same backend id stay separate entries with their own proposals`() = runTest {
        // E.g. ids numbered per conversation: the first reply of a new conversation repeats an earlier id.
        val sent = mutableListOf<List<ConfirmedProposal>>()
        val viewModel = ChatViewModel(
            RecordingRepository { text, _ -> AssistantReply(conversationId = "c1", id = "m1", text = text, proposedTasks = proposals) },
            StubTaskRepository(confirm = { sent += it; emptyList() }),
        )
        repeat(2) {
            viewModel.onInputChange("Message $it")
            viewModel.send()
        }
        val (first, second) = viewModel.uiState.value.entries.filterIsInstance<ChatEntry.Reply>()
        assertEquals("Entry keys must be unique for the message list", 4, viewModel.uiState.value.entries.map { it.key }.toSet().size)

        viewModel.openReview(first.key)
        viewModel.confirmProposals()

        assertEquals(1, sent.size)
        assertEquals(mapOf(first.key to ProposalOutcome.Added(2)), viewModel.uiState.value.proposalOutcomes)
        viewModel.openReview(second.key)
        assertEquals(second.key, viewModel.uiState.value.review!!.replyKey)
    }

    @Test
    fun `a retry sends the same client message id, so the backend can spot a repeat`() = runTest {
        var fail = true
        val repository = RecordingRepository { text, _ -> if (fail) throw AppException.Network() else reply(text) }
        var n = 0
        val viewModel = ChatViewModel(repository, StubTaskRepository(), newMessageId = { "cm-${n++}" })
        viewModel.onInputChange("Hello")
        viewModel.send()

        fail = false
        viewModel.retry(viewModel.uiState.value.outgoing.single().localId)
        viewModel.onInputChange("Thanks")
        viewModel.send()

        assertEquals(listOf("cm-0", "cm-0", "cm-1"), repository.clientMessageIds)
    }

    @Test
    fun `after a 404 a retry gets a new client message id`() = runTest {
        // The backend didn't take the attempt, so the retry (in a new conversation) is a new message.
        var notFound = false
        val repository = RecordingRepository { text, _ -> if (notFound) throw AppException.NotFound() else reply(text) }
        var n = 0
        val viewModel = ChatViewModel(repository, StubTaskRepository(), newMessageId = { "cm-${n++}" })
        viewModel.onInputChange("Hello")
        viewModel.send()

        notFound = true
        viewModel.onInputChange("And then?")
        viewModel.send()
        notFound = false
        viewModel.retry(viewModel.uiState.value.outgoing.last().localId)

        assertEquals(listOf("cm-0", "cm-1", "cm-2"), repository.clientMessageIds)
    }

    @Test
    fun `retrying an older message moves it below newer ones so its reply follows it`() = runTest {
        var fail = true
        val viewModel = ChatViewModel(RecordingRepository { text, _ -> if (fail) throw AppException.Network() else reply(text) })
        viewModel.onInputChange("Old")
        viewModel.send()
        val failed = viewModel.uiState.value.outgoing.single()

        fail = false
        viewModel.onInputChange("New")
        viewModel.send()
        viewModel.retry(failed.localId)

        val order = viewModel.uiState.value.entries.map {
            when (it) {
                is ChatEntry.Outgoing -> it.text
                is ChatEntry.Reply -> "reply:${it.reply.id}"
            }
        }
        assertEquals(listOf("New", "reply:New", "Old", "reply:Old"), order)
    }

    @Test
    fun `only one message is in flight at a time`() = runTest {
        val pending = CompletableDeferred<AssistantReply>()
        val repository = RecordingRepository { _, _ -> pending.await() }
        val viewModel = ChatViewModel(repository)

        viewModel.onInputChange("First")
        viewModel.send()
        viewModel.onInputChange("Second")
        assertTrue(viewModel.uiState.value.isSending)
        assertFalse(viewModel.uiState.value.canSend)
        viewModel.send()

        assertEquals(1, repository.calls.size)
        assertEquals("Second", viewModel.uiState.value.input) // kept for when the reply arrives

        pending.complete(reply("m1"))
        assertTrue(viewModel.uiState.value.canSend)
    }

    @Test
    fun `messages over the length limit cannot be sent`() {
        val viewModel = ChatViewModel(RecordingRepository { _, _ -> error("not expected") })

        viewModel.onInputChange("x".repeat(ChatLimits.MESSAGE_MAX))
        assertTrue(viewModel.uiState.value.canSend)

        viewModel.onInputChange("x".repeat(ChatLimits.MESSAGE_MAX + 1))
        viewModel.send()

        val state = viewModel.uiState.value
        assertTrue(state.inputTooLong)
        assertFalse(state.canSend)
        assertTrue(state.entries.isEmpty())
        assertEquals(ChatLimits.MESSAGE_MAX + 1, state.input.length) // kept, so the student can shorten it
    }

    // --- Proposed tasks: the AI proposes, the student decides.

    private val proposals = listOf(
        ProposedTask("p1", "Lab report 1", course = "CS 302", dueAt = LocalDate.of(2026, 12, 1).atTime(23, 59), dueDateOnly = true),
        ProposedTask("p2", "Midterm exam", course = "CS 302"),
    )

    private fun proposingRepository() = RecordingRepository { _, _ ->
        AssistantReply(conversationId = "c1", id = "r1", text = "I found two deadlines.", proposedTasks = proposals)
    }

    private fun chatWithProposals(confirm: suspend (List<ConfirmedProposal>) -> List<Task>): ChatViewModel =
        ChatViewModel(proposingRepository(), StubTaskRepository(confirm = confirm)).apply {
            onInputChange("Add my syllabus deadlines")
            send()
            openReview(keyOf("r1"))
        }

    @Test
    fun `review starts with every proposal accepted and unchanged`() {
        val viewModel = chatWithProposals { error("not expected") }

        val review = viewModel.uiState.value.review!!
        assertTrue(review.isOpen)
        assertEquals(listOf("p1", "p2"), review.items.map { it.proposal.id })
        assertEquals(proposals.map { it.toDraft() }, review.items.map { it.draft })
        assertTrue(review.items.all { it.accepted })
        assertEquals(2, review.acceptedCount)
        assertTrue(review.canConfirm)
    }

    @Test
    fun `confirm saves only the accepted proposals, with the student's edits`() = runTest {
        var sent: List<ConfirmedProposal>? = null
        val viewModel = chatWithProposals { sent = it; emptyList() }

        viewModel.setProposalAccepted(1, false)
        viewModel.editProposal(0)
        viewModel.updateProposalDraft(0) { it.copy(title = "Lab report 1: circuits") }
        viewModel.editProposal(null)
        viewModel.confirmProposals()

        assertEquals(listOf(ConfirmedProposal("p1", proposals[0].toDraft().copy(title = "Lab report 1: circuits"))), sent)
        val state = viewModel.uiState.value
        assertNull(state.review)
        assertEquals(ProposalOutcome.Added(1), state.proposalOutcomes[viewModel.keyOf("r1")])
    }

    @Test
    fun `nothing is saved without the student confirming`() {
        val viewModel = chatWithProposals { error("must not be called") }

        viewModel.closeReview()
        viewModel.openReview(viewModel.keyOf("r1"))
        viewModel.closeReview()

        assertTrue(viewModel.uiState.value.proposalOutcomes.isEmpty())
    }

    @Test
    fun `closing and reopening the review keeps the edits`() {
        val viewModel = chatWithProposals { error("not expected") }
        viewModel.setProposalAccepted(1, false)
        viewModel.editProposal(0)

        viewModel.closeReview()
        assertFalse(viewModel.uiState.value.review!!.isOpen)
        viewModel.openReview(viewModel.keyOf("r1"))

        val review = viewModel.uiState.value.review!!
        assertTrue(review.isOpen)
        assertNull(review.editing) // back to the list
        assertFalse(review.items[1].accepted)
    }

    @Test
    fun `an accepted proposal without a title blocks confirming, an unticked one doesn't`() {
        val viewModel = chatWithProposals { emptyList() }

        viewModel.updateProposalDraft(1) { it.copy(title = "  ") }
        assertTrue(viewModel.uiState.value.review!!.items[1].needsFix)
        assertFalse(viewModel.uiState.value.review!!.canConfirm)

        viewModel.setProposalAccepted(1, false)
        assertTrue(viewModel.uiState.value.review!!.canConfirm)
    }

    @Test
    fun `nothing accepted means nothing to confirm`() {
        val viewModel = chatWithProposals { error("not expected") }
        viewModel.setProposalAccepted(0, false)
        viewModel.setProposalAccepted(1, false)

        viewModel.confirmProposals()

        assertFalse(viewModel.uiState.value.review!!.canConfirm)
        assertTrue(viewModel.uiState.value.proposalOutcomes.isEmpty())
    }

    @Test
    fun `while confirming the review is locked and cannot be closed`() = runTest {
        val pending = CompletableDeferred<List<Task>>()
        val viewModel = chatWithProposals { pending.await() }

        viewModel.confirmProposals()
        viewModel.closeReview()
        viewModel.setProposalAccepted(0, false)
        viewModel.confirmProposals() // a second request must not start

        val review = viewModel.uiState.value.review!!
        assertTrue(review.isConfirming)
        assertTrue(review.isOpen)
        assertTrue(review.items[0].accepted)

        pending.complete(emptyList())
        assertEquals(ProposalOutcome.Added(2), viewModel.uiState.value.proposalOutcomes[viewModel.keyOf("r1")])
    }

    @Test
    fun `failed confirm keeps the review open with the error, and can be retried`() = runTest {
        var fail = true
        val viewModel = chatWithProposals { if (fail) throw AppException.Network() else emptyList() }

        viewModel.confirmProposals()
        val review = viewModel.uiState.value.review!!
        assertEquals(UserMessage.Network, review.error)
        assertFalse(review.isConfirming)
        assertTrue(review.canConfirm)

        fail = false
        viewModel.confirmProposals()
        assertEquals(ProposalOutcome.Added(2), viewModel.uiState.value.proposalOutcomes[viewModel.keyOf("r1")])
    }

    @Test
    fun `expired proposals can't be confirmed or reopened`() = runTest {
        val viewModel = chatWithProposals { throw AppException.Expired() }

        viewModel.confirmProposals()

        val state = viewModel.uiState.value
        assertEquals(ProposalOutcome.Expired, state.proposalOutcomes[viewModel.keyOf("r1")])
        assertEquals(UserMessage.ProposalsExpired, state.review!!.error)
        assertFalse(state.review.canConfirm)

        viewModel.closeReview()
        viewModel.openReview(viewModel.keyOf("r1"))
        assertFalse(viewModel.uiState.value.review!!.isOpen)
    }

    @Test
    fun `confirmed proposals can't be reviewed again`() = runTest {
        val viewModel = chatWithProposals { emptyList() }
        viewModel.confirmProposals()

        viewModel.openReview(viewModel.keyOf("r1"))

        assertNull(viewModel.uiState.value.review)
    }

    @Test
    fun `switching to another reply's review keeps the first one's edits`() {
        var replies = 0
        val viewModel = ChatViewModel(
            RecordingRepository { _, _ ->
                replies++
                AssistantReply(conversationId = "c1", id = "r$replies", text = "Reply $replies", proposedTasks = proposals)
            },
            StubTaskRepository(),
        )
        repeat(2) {
            viewModel.onInputChange("Message $it")
            viewModel.send()
        }

        viewModel.openReview(viewModel.keyOf("r1"))
        viewModel.setProposalAccepted(1, false)
        viewModel.updateProposalDraft(0) { it.copy(title = "Edited in r1") }
        viewModel.closeReview()

        viewModel.openReview(viewModel.keyOf("r2"))
        val second = viewModel.uiState.value.review!!
        assertEquals(viewModel.keyOf("r2"), second.replyKey)
        assertTrue(second.items.all { it.accepted })
        viewModel.setProposalAccepted(0, false)
        viewModel.closeReview()

        viewModel.openReview(viewModel.keyOf("r1"))
        val first = viewModel.uiState.value.review!!
        assertEquals(viewModel.keyOf("r1"), first.replyKey)
        assertTrue(first.isOpen)
        assertEquals("Edited in r1", first.items[0].draft.title)
        assertFalse(first.items[1].accepted)
        viewModel.closeReview()

        viewModel.openReview(viewModel.keyOf("r2"))
        assertFalse(viewModel.uiState.value.review!!.items[0].accepted)
    }

    @Test
    fun `proposal edits stop at the input hard cap`() {
        val viewModel = chatWithProposals { error("not expected") }
        val huge = "x".repeat(TaskFieldLimits.INPUT_HARD_CAP + 1_000)

        viewModel.updateProposalDraft(0) { it.copy(title = huge, course = huge, description = huge) }

        val draft = viewModel.uiState.value.review!!.items[0].draft
        assertEquals(TaskFieldLimits.INPUT_HARD_CAP, draft.title.length)
        assertEquals(TaskFieldLimits.INPUT_HARD_CAP, draft.course.length)
        assertEquals(TaskFieldLimits.INPUT_HARD_CAP, draft.description.length)
    }

    @Test
    fun `chat input stops at its hard cap`() {
        val viewModel = ChatViewModel(RecordingRepository { _, _ -> error("not expected") })

        viewModel.onInputChange("x".repeat(ChatLimits.INPUT_HARD_CAP + 1_000))

        assertEquals(ChatLimits.INPUT_HARD_CAP, viewModel.uiState.value.input.length)
        assertTrue(viewModel.uiState.value.inputTooLong)
    }
}
