package com.smartstudent.ai.ui.documents.ask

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
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import com.smartstudent.ai.R
import com.smartstudent.ai.domain.model.AcademicAnswer
import com.smartstudent.ai.domain.model.AcademicQuestionLimits
import com.smartstudent.ai.domain.model.Citation
import com.smartstudent.ai.domain.model.Document
import com.smartstudent.ai.domain.model.DocumentKind
import com.smartstudent.ai.domain.model.DocumentStatus
import com.smartstudent.ai.ui.common.CitationRow
import com.smartstudent.ai.ui.common.MessageView
import com.smartstudent.ai.ui.common.UiState
import com.smartstudent.ai.ui.common.asString
import com.smartstudent.ai.ui.theme.SmartStudentTheme
import java.time.LocalDateTime

@Composable
fun AskDocumentsRoute(
    onBack: () -> Unit,
    viewModel: AskDocumentsViewModel = viewModel(factory = AskDocumentsViewModel.Factory),
) {
    val state by viewModel.uiState.collectAsStateWithLifecycle()
    AskDocumentsScreen(
        state = state,
        onBack = onBack,
        onQuestionChange = viewModel::onQuestionChange,
        onAsk = viewModel::ask,
        onChooseSources = viewModel::openSourcePicker,
        onSourcesChosen = viewModel::chooseSources,
        onSourcePickerClosed = viewModel::closeSourcePicker,
        onReloadDocuments = viewModel::loadDocuments,
        onErrorShown = viewModel::errorShown,
    )
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun AskDocumentsScreen(
    state: AskDocumentsUiState,
    onBack: () -> Unit,
    onQuestionChange: (String) -> Unit,
    onAsk: () -> Unit,
    modifier: Modifier = Modifier,
    onChooseSources: () -> Unit = {},
    onSourcesChosen: (Set<String>) -> Unit = {},
    onSourcePickerClosed: () -> Unit = {},
    onReloadDocuments: () -> Unit = {},
    onErrorShown: () -> Unit = {},
) {
    val snackbarHostState = remember { SnackbarHostState() }
    val error = state.error?.asString()
    LaunchedEffect(error) {
        if (error != null) {
            snackbarHostState.showSnackbar(error)
            onErrorShown()
        }
    }

    Scaffold(
        modifier = modifier,
        topBar = {
            TopAppBar(
                title = { Text(stringResource(R.string.ask_title)) },
                navigationIcon = {
                    IconButton(onClick = onBack) {
                        Icon(painterResource(R.drawable.ic_arrow_back), contentDescription = stringResource(R.string.action_back))
                    }
                },
            )
        },
        snackbarHost = { SnackbarHost(snackbarHostState) },
        bottomBar = {
            QuestionBar(
                value = state.question,
                length = state.questionLength,
                tooLong = state.questionTooLong,
                enabled = state.asking == null,
                onValueChange = onQuestionChange,
                onAsk = onAsk,
                askEnabled = state.canAsk,
            )
        },
    ) { padding ->
        Column(Modifier.padding(padding).fillMaxSize()) {
            SourcesRow(state, onChooseSources, onReloadDocuments)
            HorizontalDivider()
            when {
                state.exchanges.isEmpty() && state.asking == null -> MessageView(
                    stringResource(if (state.hasNoReadyDocuments) R.string.ask_no_documents else R.string.ask_empty),
                )
                else -> ExchangeList(state)
            }
        }
    }

    if (state.isPickingSources) {
        val documents = (state.readyDocuments as? UiState.Success)?.data.orEmpty()
        SourcePickerDialog(documents, state.selectedIds.orEmpty(), onSourcesChosen, onSourcePickerClosed)
    }
}

/** Which documents the question searches, with the way to change it. */
@Composable
private fun SourcesRow(state: AskDocumentsUiState, onChooseSources: () -> Unit, onReload: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().padding(start = 16.dp, end = 8.dp, top = 4.dp, bottom = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        val documents = state.readyDocuments
        val label = when (documents) {
            UiState.Loading -> stringResource(R.string.state_loading)
            UiState.Empty -> stringResource(R.string.ask_sources_none)
            is UiState.Error -> stringResource(R.string.ask_documents_error)
            is UiState.Success -> state.selectedIds?.let { pluralStringResource(R.plurals.ask_sources_some, it.size, it.size) }
                ?: pluralStringResource(R.plurals.ask_sources_all, documents.data.size, documents.data.size)
        }
        Text(
            label,
            style = MaterialTheme.typography.bodyMedium,
            color = if (documents is UiState.Error) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.weight(1f),
        )
        when (documents) {
            is UiState.Error -> TextButton(onClick = onReload) { Text(stringResource(R.string.action_retry)) }
            is UiState.Success -> {
                val description = stringResource(R.string.ask_sources_change_description)
                TextButton(onClick = onChooseSources, modifier = Modifier.semantics { contentDescription = description }) {
                    Text(stringResource(R.string.ask_sources_change))
                }
            }
            else -> Unit
        }
    }
}

@Composable
private fun ExchangeList(state: AskDocumentsUiState) {
    val listState = rememberLazyListState()
    val itemCount = state.exchanges.size * 2 + if (state.asking != null) 2 else 0
    LaunchedEffect(state.exchanges.size, state.asking) {
        if (itemCount > 0) listState.animateScrollToItem(itemCount - 1)
    }
    LazyColumn(
        state = listState,
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        state.exchanges.forEach { exchange ->
            item(key = "q-${exchange.localId}") { QuestionBubble(exchange.question) }
            item(key = "a-${exchange.localId}") { AnswerCard(exchange) }
        }
        state.asking?.let { question ->
            item(key = "q-asking") { QuestionBubble(question) }
            item(key = "a-asking") { SearchingIndicator() }
        }
    }
}

@Composable
private fun QuestionBubble(text: String) {
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
        Surface(
            color = MaterialTheme.colorScheme.primaryContainer,
            contentColor = MaterialTheme.colorScheme.onPrimaryContainer,
            shape = RoundedCornerShape(16.dp),
            modifier = Modifier.widthIn(max = 300.dp),
        ) {
            Text(text, style = MaterialTheme.typography.bodyLarge, modifier = Modifier.padding(12.dp))
        }
    }
}

@Composable
private fun AnswerCard(exchange: AskExchange) {
    val colors = MaterialTheme.colorScheme
    val insufficient = exchange.answer is AcademicAnswer.InsufficientEvidence
    Surface(
        color = if (insufficient) colors.surfaceContainer else colors.surfaceContainerHigh,
        contentColor = colors.onSurface,
        shape = RoundedCornerShape(16.dp),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            when (val answer = exchange.answer) {
                is AcademicAnswer.Answered -> {
                    Text(answer.text, style = MaterialTheme.typography.bodyLarge)
                    if (answer.citations.isNotEmpty()) {
                        HorizontalDivider()
                        Text(stringResource(R.string.ask_sources), style = MaterialTheme.typography.labelLarge, color = colors.tertiary)
                        // Here the passage is the point, so it isn't cut as short as in the chat.
                        answer.citations.forEach { CitationRow(it, excerptMaxLines = 6) }
                    }
                }
                AcademicAnswer.InsufficientEvidence -> {
                    Text(stringResource(R.string.ask_insufficient_title), style = MaterialTheme.typography.titleSmall)
                    Text(stringResource(R.string.ask_insufficient_body), style = MaterialTheme.typography.bodyMedium, color = colors.onSurfaceVariant)
                }
            }
            if (exchange.sourceNames.isNotEmpty()) {
                Text(
                    stringResource(R.string.ask_searched_in, exchange.sourceNames.joinToString(", ")),
                    style = MaterialTheme.typography.bodySmall,
                    color = colors.onSurfaceVariant,
                    maxLines = 3,
                    overflow = TextOverflow.Ellipsis,
                )
            }
        }
    }
}

@Composable
private fun SearchingIndicator() {
    Surface(color = MaterialTheme.colorScheme.surfaceContainerHigh, shape = RoundedCornerShape(16.dp)) {
        Row(
            modifier = Modifier.padding(horizontal = 12.dp, vertical = 10.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            CircularProgressIndicator(Modifier.size(16.dp), strokeWidth = 2.dp)
            Text(stringResource(R.string.ask_searching), style = MaterialTheme.typography.bodyMedium)
        }
    }
}

@Composable
private fun QuestionBar(
    value: String,
    length: Int,
    tooLong: Boolean,
    enabled: Boolean,
    onValueChange: (String) -> Unit,
    onAsk: () -> Unit,
    askEnabled: Boolean,
) {
    Surface(tonalElevation = 3.dp, modifier = Modifier.imePadding()) {
        Row(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            OutlinedTextField(
                value = value,
                onValueChange = onValueChange,
                enabled = enabled,
                placeholder = { Text(stringResource(R.string.ask_input_hint)) },
                maxLines = 4,
                isError = tooLong,
                supportingText = if (length >= AcademicQuestionLimits.COUNTER_THRESHOLD) {
                    { Text(stringResource(R.string.chat_input_counter, length, AcademicQuestionLimits.QUESTION_MAX)) }
                } else {
                    null
                },
                modifier = Modifier.weight(1f),
            )
            IconButton(onClick = onAsk, enabled = askEnabled) {
                Icon(painterResource(R.drawable.ic_send), contentDescription = stringResource(R.string.ask_action))
            }
        }
    }
}

/** Ticks the documents to search; none ticked means all ready documents. */
@Composable
private fun SourcePickerDialog(
    documents: List<Document>,
    selected: Set<String>,
    onApply: (Set<String>) -> Unit,
    onDismiss: () -> Unit,
) {
    var chosen by rememberSaveable { mutableStateOf(selected.toList()) }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(stringResource(R.string.ask_sources_dialog_title)) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState())) {
                Text(
                    stringResource(R.string.ask_sources_dialog_hint),
                    style = MaterialTheme.typography.bodySmall,
                    modifier = Modifier.padding(bottom = 8.dp),
                )
                documents.forEach { document ->
                    val checked = document.id in chosen
                    Row(
                        Modifier
                            .fillMaxWidth()
                            .toggleable(value = checked, role = Role.Checkbox) { on ->
                                chosen = if (on) chosen + document.id else chosen - document.id
                            }
                            .padding(vertical = 4.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Checkbox(checked = checked, onCheckedChange = null)
                        Text(
                            document.filename,
                            style = MaterialTheme.typography.bodyLarge,
                            maxLines = 2,
                            overflow = TextOverflow.Ellipsis,
                            modifier = Modifier.padding(start = 8.dp),
                        )
                    }
                }
            }
        },
        confirmButton = { TextButton(onClick = { onApply(chosen.toSet()) }) { Text(stringResource(R.string.ask_sources_apply)) } },
        dismissButton = { TextButton(onClick = onDismiss) { Text(stringResource(R.string.action_cancel)) } },
    )
}

@Preview(showSystemUi = true)
@Composable
private fun AskDocumentsScreenPreview() {
    val now = LocalDateTime.now()
    SmartStudentTheme {
        AskDocumentsScreen(
            state = AskDocumentsUiState(
                readyDocuments = UiState.Success(listOf(Document("d1", "os-lecture-7.pdf", DocumentKind.PDF, DocumentStatus.READY, 42, uploadedAt = now))),
                exchanges = listOf(
                    AskExchange(
                        0,
                        "How does round-robin scheduling work?",
                        AcademicAnswer.Answered(
                            "Each process gets a fixed time quantum and goes to the back of the queue when it runs out.",
                            listOf(Citation("d1", "os-lecture-7.pdf", page = 12, excerpt = "Each process gets a small unit of CPU time (time quantum)…")),
                        ),
                    ),
                    AskExchange(1, "When is the final exam?", AcademicAnswer.InsufficientEvidence),
                ),
            ),
            onBack = {},
            onQuestionChange = {},
            onAsk = {},
        )
    }
}
