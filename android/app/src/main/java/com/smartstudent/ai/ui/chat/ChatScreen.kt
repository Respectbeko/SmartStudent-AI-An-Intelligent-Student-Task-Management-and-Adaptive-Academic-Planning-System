package com.smartstudent.ai.ui.chat

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import com.smartstudent.ai.R
import com.smartstudent.ai.domain.model.AssistantReply
import com.smartstudent.ai.domain.model.Citation
import com.smartstudent.ai.domain.model.ProposedTask
import com.smartstudent.ai.ui.common.MessageView
import com.smartstudent.ai.ui.common.UserMessage
import com.smartstudent.ai.ui.common.asString
import com.smartstudent.ai.ui.theme.SmartStudentTheme

@Composable
fun ChatRoute(viewModel: ChatViewModel = viewModel(factory = ChatViewModel.Factory)) {
    val state by viewModel.uiState.collectAsStateWithLifecycle()
    ChatScreen(
        state = state,
        onInputChange = viewModel::onInputChange,
        onSend = viewModel::send,
        onRetry = viewModel::retry,
        onReviewProposals = viewModel::openReview,
        reviewActions = ProposalReviewActions(
            onClose = viewModel::closeReview,
            onToggle = viewModel::setProposalAccepted,
            onEdit = viewModel::editProposal,
            onDraftChange = viewModel::updateProposalDraft,
            onConfirm = viewModel::confirmProposals,
        ),
    )
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ChatScreen(
    state: ChatUiState,
    onInputChange: (String) -> Unit,
    onSend: () -> Unit,
    onRetry: (Long) -> Unit,
    modifier: Modifier = Modifier,
    onReviewProposals: (replyKey: String) -> Unit = {},
    reviewActions: ProposalReviewActions = ProposalReviewActions(),
) {
    Scaffold(
        modifier = modifier,
        topBar = { TopAppBar(title = { Text(stringResource(R.string.chat_title)) }) },
        bottomBar = {
            ChatInputBar(
                value = state.input,
                length = state.inputLength,
                tooLong = state.inputTooLong,
                onValueChange = onInputChange,
                onSend = onSend,
                sendEnabled = state.canSend,
            )
        },
    ) { padding ->
        Column(Modifier.padding(padding).fillMaxSize()) {
            state.error?.let { ErrorBanner(it) }
            if (state.entries.isEmpty()) {
                MessageView(stringResource(R.string.chat_empty))
            } else {
                MessageList(state, onRetry, onReviewProposals)
            }
        }
    }

    state.review?.takeIf { it.isOpen }?.let { ProposalReviewSheet(it, reviewActions) }
}

@Composable
private fun ErrorBanner(error: UserMessage) {
    Surface(
        color = MaterialTheme.colorScheme.errorContainer,
        contentColor = MaterialTheme.colorScheme.onErrorContainer,
        modifier = Modifier.fillMaxWidth(),
    ) {
        Text(
            text = error.asString(),
            style = MaterialTheme.typography.bodyMedium,
            modifier = Modifier.padding(horizontal = 16.dp, vertical = 12.dp),
        )
    }
}

@Composable
private fun MessageList(state: ChatUiState, onRetry: (Long) -> Unit, onReviewProposals: (String) -> Unit) {
    val listState = rememberLazyListState()
    val itemCount = state.entries.size + if (state.isSending) 1 else 0
    // Keyed on both: when a reply replaces the "thinking" bubble the item count stays the same.
    LaunchedEffect(state.entries.size, state.isSending) {
        listState.animateScrollToItem(itemCount - 1)
    }
    LazyColumn(
        state = listState,
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        items(state.entries, key = { it.key }) { entry ->
            when (entry) {
                is ChatEntry.Outgoing -> OutgoingBubble(entry, retryEnabled = !state.isSending, onRetry = { onRetry(entry.localId) })
                is ChatEntry.Reply -> ReplyBubble(
                    reply = entry.reply,
                    outcome = state.proposalOutcomes[entry.key],
                    onReviewProposals = { onReviewProposals(entry.key) },
                )
            }
        }
        if (state.isSending) {
            item(key = "thinking") { ThinkingBubble() }
        }
    }
}

@Composable
private fun OutgoingBubble(message: ChatEntry.Outgoing, retryEnabled: Boolean, onRetry: () -> Unit) {
    val colors = MaterialTheme.colorScheme
    Column(Modifier.fillMaxWidth(), horizontalAlignment = Alignment.End) {
        Surface(
            color = colors.primaryContainer,
            contentColor = colors.onPrimaryContainer,
            shape = RoundedCornerShape(16.dp),
            modifier = Modifier.widthIn(max = 300.dp),
        ) {
            Text(message.text, modifier = Modifier.padding(12.dp), style = MaterialTheme.typography.bodyLarge)
        }
        if (message.delivery == Delivery.FAILED) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(
                    stringResource(R.string.chat_not_sent),
                    style = MaterialTheme.typography.labelMedium,
                    color = colors.error,
                )
                TextButton(onClick = onRetry, enabled = retryEnabled) { Text(stringResource(R.string.action_retry)) }
            }
        }
    }
}

@Composable
private fun ReplyBubble(reply: AssistantReply, outcome: ProposalOutcome?, onReviewProposals: () -> Unit) {
    val colors = MaterialTheme.colorScheme
    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(4.dp)) {
        // A reply that only proposes tasks may have no text; don't draw an empty bubble for it.
        val hasText = reply.text.isNotBlank()
        if (hasText || reply.citations.isNotEmpty()) Surface(
            color = colors.surfaceContainerHigh,
            contentColor = colors.onSurface,
            shape = RoundedCornerShape(16.dp),
            modifier = Modifier.widthIn(max = 300.dp),
        ) {
            Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                if (hasText) Text(reply.text, style = MaterialTheme.typography.bodyLarge)
                if (reply.citations.isNotEmpty()) {
                    if (hasText) HorizontalDivider()
                    Text(
                        stringResource(R.string.chat_sources),
                        style = MaterialTheme.typography.labelLarge,
                        color = colors.tertiary,
                    )
                    reply.citations.forEach { CitationRow(it) }
                }
            }
        }
        if (reply.proposedTasks.isNotEmpty()) {
            ProposalStatus(reply.proposedTasks.size, outcome, onReviewProposals)
        }
    }
}

/** Under a reply that proposes tasks: the way into the review, or what became of the proposals. */
@Composable
private fun ProposalStatus(count: Int, outcome: ProposalOutcome?, onReview: () -> Unit) {
    when (outcome) {
        null -> FilledTonalButton(onClick = onReview) {
            Text(pluralStringResource(R.plurals.chat_proposals_review, count, count))
        }
        is ProposalOutcome.Added -> Text(
            text = pluralStringResource(R.plurals.chat_proposals_added, outcome.count, outcome.count),
            style = MaterialTheme.typography.labelLarge,
            color = MaterialTheme.colorScheme.tertiary,
            modifier = Modifier.padding(horizontal = 4.dp),
        )
        ProposalOutcome.Expired -> Text(
            text = stringResource(R.string.chat_proposals_expired),
            style = MaterialTheme.typography.labelLarge,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.padding(horizontal = 4.dp),
        )
    }
}

@Composable
private fun CitationRow(citation: Citation) {
    val position = citation.location
        ?: citation.page?.let { stringResource(R.string.chat_citation_page, it) }
    Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
        Text(
            text = if (position == null) citation.documentName else stringResource(R.string.chat_citation_label, citation.documentName, position),
            style = MaterialTheme.typography.labelMedium,
        )
        Text(
            text = citation.excerpt,
            style = MaterialTheme.typography.bodySmall,
            fontStyle = FontStyle.Italic,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            maxLines = 3,
        )
    }
}

@Composable
private fun ThinkingBubble() {
    val description = stringResource(R.string.chat_thinking)
    Surface(
        color = MaterialTheme.colorScheme.surfaceContainerHigh,
        shape = RoundedCornerShape(16.dp),
    ) {
        Row(
            modifier = Modifier.padding(horizontal = 12.dp, vertical = 10.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            CircularProgressIndicator(Modifier.size(16.dp), strokeWidth = 2.dp)
            Text(description, style = MaterialTheme.typography.bodyMedium)
        }
    }
}

@Composable
private fun ChatInputBar(
    value: String,
    length: Int,
    tooLong: Boolean,
    onValueChange: (String) -> Unit,
    onSend: () -> Unit,
    sendEnabled: Boolean,
) {
    Surface(tonalElevation = 3.dp, modifier = Modifier.imePadding()) {
        Row(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            OutlinedTextField(
                value = value,
                onValueChange = onValueChange,
                placeholder = { Text(stringResource(R.string.chat_input_hint)) },
                maxLines = 4,
                isError = tooLong,
                // The counter only appears near the limit, so it doesn't clutter normal messages.
                supportingText = if (length >= ChatLimits.COUNTER_THRESHOLD) {
                    { Text(stringResource(R.string.chat_input_counter, length, ChatLimits.MESSAGE_MAX)) }
                } else {
                    null
                },
                modifier = Modifier.weight(1f),
            )
            IconButton(onClick = onSend, enabled = sendEnabled) {
                Icon(painterResource(R.drawable.ic_send), contentDescription = stringResource(R.string.action_send))
            }
        }
    }
}

@Preview(showSystemUi = true)
@Composable
private fun ChatScreenPreview() {
    SmartStudentTheme {
        ChatScreen(
            state = ChatUiState(
                entries = listOf(
                    ChatEntry.Outgoing(2, "Add the deadlines from the syllabus", Delivery.SENT),
                    ChatEntry.Reply(
                        3,
                        AssistantReply(
                            conversationId = "c1",
                            id = "m2",
                            text = "I found two deadlines. Check them before I add them.",
                            proposedTasks = listOf(
                                ProposedTask("p1", "Lab report 1", course = "CS 302"),
                                ProposedTask("p2", "Midterm exam", course = "CS 302"),
                            ),
                        ),
                    ),
                    ChatEntry.Outgoing(0, "What does the syllabus say about the final exam?", Delivery.SENT),
                    ChatEntry.Reply(
                        1,
                        AssistantReply(
                            conversationId = "c1",
                            id = "m1",
                            text = "The final exam is worth 40% and covers chapters 1 to 9.",
                            citations = listOf(
                                Citation("d1", "CS302_syllabus.pdf", page = 2, excerpt = "Final exam (40%): chapters 1–9."),
                            ),
                        ),
                    ),
                    ChatEntry.Outgoing(1, "And the lab reports?", Delivery.FAILED),
                ),
                error = UserMessage.ServiceUnavailable,
            ),
            onInputChange = {},
            onSend = {},
            onRetry = {},
        )
    }
}
