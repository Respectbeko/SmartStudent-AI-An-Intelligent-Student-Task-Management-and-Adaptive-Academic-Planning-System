package com.smartstudent.ai.ui.chat

import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import com.smartstudent.ai.data.AppException
import com.smartstudent.ai.data.repository.ChatRepository
import com.smartstudent.ai.data.repository.TaskRepository
import com.smartstudent.ai.di.appContainer
import com.smartstudent.ai.domain.model.AssistantReply
import com.smartstudent.ai.domain.model.ConfirmedProposal
import com.smartstudent.ai.domain.model.TaskDraft
import com.smartstudent.ai.ui.common.UserMessage
import com.smartstudent.ai.ui.common.toUserMessage
import com.smartstudent.ai.ui.tasks.edit.capInput
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import java.util.UUID

enum class Delivery { SENDING, SENT, FAILED }

/** Limits for chat messages. The backend may enforce its own; its `422` message is shown then. */
object ChatLimits {
    const val MESSAGE_MAX = 2_000

    /** The character counter appears once a message gets this close to the limit. */
    const val COUNTER_THRESHOLD = MESSAGE_MAX - 200

    /** Typing stops here, far above [MESSAGE_MAX], so "too long" still shows but a huge paste stays bounded. */
    const val INPUT_HARD_CAP = 10_000
}

/** One row of the conversation. */
sealed interface ChatEntry {
    val key: String

    data class Outgoing(val localId: Long, val text: String, val delivery: Delivery) : ChatEntry {
        override val key: String get() = "out-$localId"
    }

    /**
     * [localId] is assigned by the app, so [key] stays unique even if the backend repeats a message id
     * (e.g. ids numbered per conversation). The key also identifies the reply's proposal review and outcome.
     */
    data class Reply(val localId: Long, val reply: AssistantReply) : ChatEntry {
        override val key: String get() = "reply-$localId"
    }
}

data class ChatUiState(
    val entries: List<ChatEntry> = emptyList(),
    val input: String = "",
    /** A message is waiting for its reply. Only one is in flight at a time, so replies stay in order. */
    val isSending: Boolean = false,
    /** Why the last send failed; shown as a banner until the next send. */
    val error: UserMessage? = null,
    /** The proposals the student is reviewing, if any. */
    val review: ProposalReview? = null,
    /** Reply [ChatEntry.key] to what happened to its proposals. */
    val proposalOutcomes: Map<String, ProposalOutcome> = emptyMap(),
) {
    /** Counted on the trimmed text, because that's what is sent. */
    val inputLength: Int get() = input.trim().length
    val inputTooLong: Boolean get() = inputLength > ChatLimits.MESSAGE_MAX
    val canSend: Boolean get() = input.isNotBlank() && !inputTooLong && !isSending
}

/**
 * Chat with the AI assistant through the backend. Messages live in memory for this session;
 * conversation history from `chat/conversations/{id}/messages` comes with the network wiring.
 *
 * Replies can propose tasks. The AI proposes, the student decides: proposals are only saved
 * through [confirmProposals], after the student reviewed and possibly edited them.
 */
class ChatViewModel(
    private val repository: ChatRepository,
    private val taskRepository: TaskRepository,
    private val newMessageId: () -> String = { UUID.randomUUID().toString() },
) : ViewModel() {

    private val _uiState = MutableStateFlow(ChatUiState())
    val uiState: StateFlow<ChatUiState> = _uiState.asStateFlow()

    private var nextId = 0L
    private var conversationId: String? = null

    /** Outgoing localId to the client message id sent with it; Retry reuses it so the backend can spot a repeat. */
    private val clientMessageIds = mutableMapOf<Long, String>()

    /** Closed reviews of other replies, so switching between replies keeps each one's edits. */
    private val parkedReviews = mutableMapOf<String, ProposalReview>()

    fun onInputChange(text: String) {
        _uiState.update { it.copy(input = text.take(ChatLimits.INPUT_HARD_CAP)) }
    }

    fun send() {
        val state = _uiState.value
        if (!state.canSend) return
        val message = ChatEntry.Outgoing(localId = nextId++, text = state.input.trim(), delivery = Delivery.SENDING)
        _uiState.update { it.copy(entries = it.entries + message, input = "") }
        deliver(message)
    }

    /** Sends a failed message again. */
    fun retry(localId: Long) {
        if (_uiState.value.isSending) return
        val message = _uiState.value.entries
            .filterIsInstance<ChatEntry.Outgoing>()
            .firstOrNull { it.localId == localId && it.delivery == Delivery.FAILED } ?: return
        // Move it to the end so its reply appears right below it, after any newer messages.
        _uiState.update { it.copy(entries = it.entries - message + message) }
        deliver(message)
    }

    private fun deliver(message: ChatEntry.Outgoing) {
        setDelivery(message.localId, Delivery.SENDING)
        _uiState.update { it.copy(isSending = true, error = null) }
        val sentIn = conversationId
        val clientMessageId = clientMessageIds.getOrPut(message.localId, newMessageId)
        viewModelScope.launch {
            try {
                val reply = repository.send(message.text, sentIn, clientMessageId)
                // A message sent within a conversation stays in it. Only a message that started one adopts the
                // reply's id: a retry can get back a stored reply from an older conversation (its first attempt
                // timed out after the backend had started one), which mustn't pull the chat away from the current one.
                if (sentIn == null) conversationId = reply.conversationId
                setDelivery(message.localId, Delivery.SENT)
                _uiState.update { it.copy(entries = it.entries + ChatEntry.Reply(nextId++, reply), isSending = false) }
            } catch (e: CancellationException) {
                throw e
            } catch (e: AppException.NotFound) {
                // The backend doesn't know the conversation (expired or deleted; not in the contract yet). Forget it,
                // so Retry or the next message starts a new conversation instead of failing the same way forever.
                if (sentIn != null && conversationId == sentIn) conversationId = null
                // The backend didn't take this attempt, so Retry is a new message (possibly in a new conversation).
                clientMessageIds.remove(message.localId)
                setDelivery(message.localId, Delivery.FAILED)
                // Without a conversation, a 404 can only mean the chat endpoint itself is missing.
                val error = if (sentIn != null) UserMessage.ConversationEnded else UserMessage.ServiceUnavailable
                _uiState.update { it.copy(isSending = false, error = error) }
            } catch (e: Exception) {
                setDelivery(message.localId, Delivery.FAILED)
                _uiState.update { it.copy(isSending = false, error = e.toUserMessage()) }
            }
        }
    }

    /** Opens the review sheet for the proposals of the reply with [ChatEntry.key] [replyKey], keeping earlier edits. */
    fun openReview(replyKey: String) {
        val state = _uiState.value
        if (replyKey in state.proposalOutcomes) return
        val current = state.review
        if (current != null && current.replyKey == replyKey) {
            _uiState.update { it.copy(review = current.copy(isOpen = true, editing = null)) }
            return
        }
        if (current?.isConfirming == true) return
        val reply = state.entries.filterIsInstance<ChatEntry.Reply>().firstOrNull { it.key == replyKey }?.reply ?: return
        if (reply.proposedTasks.isEmpty()) return
        val next = parkedReviews.remove(replyKey)?.copy(isOpen = true, editing = null)
            ?: ProposalReview(replyKey, reply.proposedTasks.map(::ProposalItem))
        if (current != null) parkedReviews[current.replyKey] = current.copy(isOpen = false, editing = null)
        _uiState.update { it.copy(review = next) }
    }

    /** Closes the sheet. Ignored while confirming, so the request can't be cut off halfway. */
    fun closeReview() = updateReview { if (it.isConfirming) it else it.copy(isOpen = false, editing = null) }

    fun setProposalAccepted(index: Int, accepted: Boolean) = editItem(index) { it.copy(accepted = accepted) }

    /** Shows the form for proposal [index], or the list again when null. */
    fun editProposal(index: Int?) = updateReview {
        if (it.isLocked || (index != null && index !in it.items.indices)) it else it.copy(editing = index)
    }

    fun updateProposalDraft(index: Int, change: (TaskDraft) -> TaskDraft) = editItem(index) { it.copy(draft = change(it.draft).capInput()) }

    /** Saves the accepted proposals as tasks. All or nothing; the rest are discarded. */
    fun confirmProposals() {
        val review = _uiState.value.review ?: return
        if (!review.canConfirm) return
        val accepted = review.items.filter { it.accepted }.map { ConfirmedProposal(it.proposal.id, it.draft) }
        updateReview { it.copy(isConfirming = true, editing = null, error = null) }
        viewModelScope.launch {
            try {
                taskRepository.confirmProposals(accepted)
                _uiState.update {
                    it.copy(review = null, proposalOutcomes = it.proposalOutcomes + (review.replyKey to ProposalOutcome.Added(accepted.size)))
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: AppException.Expired) {
                _uiState.update {
                    it.copy(
                        review = it.review?.copy(isConfirming = false, expired = true, error = e.toUserMessage()),
                        proposalOutcomes = it.proposalOutcomes + (review.replyKey to ProposalOutcome.Expired),
                    )
                }
            } catch (e: Exception) {
                updateReview { it.copy(isConfirming = false, error = e.toUserMessage()) }
            }
        }
    }

    private fun editItem(index: Int, change: (ProposalItem) -> ProposalItem) = updateReview { review ->
        if (review.isLocked || index !in review.items.indices) {
            review
        } else {
            review.copy(items = review.items.mapIndexed { i, item -> if (i == index) change(item) else item }, error = null)
        }
    }

    private fun updateReview(change: (ProposalReview) -> ProposalReview) = _uiState.update { state ->
        state.review?.let { state.copy(review = change(it)) } ?: state
    }

    private fun setDelivery(localId: Long, delivery: Delivery) = _uiState.update { state ->
        state.copy(
            entries = state.entries.map {
                if (it is ChatEntry.Outgoing && it.localId == localId) it.copy(delivery = delivery) else it
            },
        )
    }

    companion object {
        val Factory: ViewModelProvider.Factory = viewModelFactory {
            initializer {
                val container = appContainer()
                ChatViewModel(container.chatRepository, container.taskRepository)
            }
        }
    }
}
