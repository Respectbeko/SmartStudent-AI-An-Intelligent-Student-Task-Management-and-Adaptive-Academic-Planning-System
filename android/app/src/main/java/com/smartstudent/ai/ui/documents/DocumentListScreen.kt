package com.smartstudent.ai.ui.documents

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ExtendedFloatingActionButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedCard
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalLocale
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.CustomAccessibilityAction
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.customActions
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.LifecycleResumeEffect
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import com.smartstudent.ai.R
import com.smartstudent.ai.domain.model.Document
import com.smartstudent.ai.domain.model.DocumentKind
import com.smartstudent.ai.domain.model.DocumentLimits
import com.smartstudent.ai.domain.model.DocumentMimeTypes
import com.smartstudent.ai.domain.model.DocumentStatus
import com.smartstudent.ai.ui.common.MessageView
import com.smartstudent.ai.ui.common.UiState
import com.smartstudent.ai.ui.common.UiStateContent
import com.smartstudent.ai.ui.common.asString
import com.smartstudent.ai.ui.theme.SmartStudentTheme
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter
import java.time.format.FormatStyle

/**
 * [pickFile] replaces the system file picker; tests pass one that hands a file straight to the ViewModel.
 */
@Composable
fun DocumentListRoute(
    onAsk: () -> Unit,
    viewModel: DocumentListViewModel = viewModel(factory = DocumentListViewModel.Factory),
    pickFile: (() -> Unit)? = null,
) {
    val state by viewModel.uiState.collectAsStateWithLifecycle()
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) viewModel.onFilePicked(uri.toString())
    }
    // Processing documents are polled only while the screen is visible.
    LifecycleResumeEffect(viewModel) {
        viewModel.startPolling()
        onPauseOrDispose { viewModel.stopPolling() }
    }
    DocumentListScreen(
        state = state,
        onUpload = pickFile ?: { picker.launch(DocumentMimeTypes.all.toTypedArray()) },
        onAsk = onAsk,
        onRetry = viewModel::retry,
        onRefresh = viewModel::refresh,
        onDelete = viewModel::requestDelete,
        onConfirmDelete = viewModel::confirmDelete,
        onCancelDelete = viewModel::cancelDelete,
        onMessageShown = viewModel::messageShown,
    )
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun DocumentListScreen(
    state: DocumentListUiState,
    onUpload: () -> Unit,
    onAsk: () -> Unit,
    onRetry: () -> Unit,
    modifier: Modifier = Modifier,
    onRefresh: () -> Unit = {},
    onDelete: (Document) -> Unit = {},
    onConfirmDelete: () -> Unit = {},
    onCancelDelete: () -> Unit = {},
    onMessageShown: () -> Unit = {},
) {
    val snackbarHostState = remember { SnackbarHostState() }
    val message = state.message?.asString()
    LaunchedEffect(message) {
        if (message != null) {
            snackbarHostState.showSnackbar(message)
            onMessageShown()
        }
    }

    Scaffold(
        modifier = modifier,
        topBar = { TopAppBar(title = { Text(stringResource(R.string.documents_title)) }) },
        snackbarHost = { SnackbarHost(snackbarHostState) },
        floatingActionButton = {
            // Hidden while a file uploads: one upload at a time.
            if (!state.isUploading) {
                val uploadLabel = stringResource(R.string.documents_upload)
                ExtendedFloatingActionButton(
                    onClick = onUpload,
                    // The FAB keeps its text out of the semantics tree, so name it explicitly for TalkBack.
                    modifier = Modifier.semantics { contentDescription = uploadLabel },
                    icon = { Icon(painterResource(R.drawable.ic_add), contentDescription = null) },
                    text = { Text(uploadLabel) },
                )
            }
        },
    ) { padding ->
        Column(Modifier.padding(padding).fillMaxSize()) {
            state.uploadingName?.let { UploadProgress(it) }
            val emptyMessage = stringResource(R.string.documents_empty)
            val refreshLabel = stringResource(R.string.documents_refresh)
            UiStateContent(
                // An empty list can be pulled too, so it's drawn inside the list below.
                state = state.documents.let { if (it is UiState.Empty) UiState.Success(emptyList()) else it },
                emptyMessage = emptyMessage,
                onRetry = onRetry,
            ) { documents ->
                // TalkBack users can't easily pull, so the nodes it focuses offer the same refresh as an action.
                val refreshAction = Modifier.semantics {
                    customActions = listOf(CustomAccessibilityAction(refreshLabel) { onRefresh(); true })
                }
                PullToRefreshBox(isRefreshing = state.isRefreshing, onRefresh = onRefresh) {
                    LazyColumn(
                        modifier = Modifier.fillMaxSize(),
                        // Extra bottom space so the last card isn't hidden behind the FAB.
                        contentPadding = PaddingValues(start = 16.dp, top = 16.dp, end = 16.dp, bottom = 96.dp),
                        verticalArrangement = Arrangement.spacedBy(12.dp),
                    ) {
                        item(key = "ask") { AskCard(canAsk = state.canAsk, onAsk = onAsk, hasDocuments = documents.isNotEmpty()) }
                        if (documents.isEmpty()) {
                            item(key = "empty") {
                                Column(
                                    Modifier.fillMaxWidth().semantics(mergeDescendants = true) {}.then(refreshAction),
                                    horizontalAlignment = Alignment.CenterHorizontally,
                                ) {
                                    MessageView(emptyMessage)
                                    TypesHint()
                                }
                            }
                        } else {
                            item(key = "types") { TypesHint(Modifier.fillMaxWidth()) }
                        }
                        items(documents, key = { it.id }) { document ->
                            DocumentCard(
                                document = document,
                                deleting = document.id in state.deletingIds,
                                onDelete = { onDelete(document) },
                                modifier = refreshAction,
                            )
                        }
                    }
                }
            }
        }
    }

    state.pendingDelete?.let { document ->
        AlertDialog(
            onDismissRequest = onCancelDelete,
            title = { Text(stringResource(R.string.documents_delete_title)) },
            text = { Text(stringResource(R.string.documents_delete_message, document.filename)) },
            confirmButton = { TextButton(onClick = onConfirmDelete) { Text(stringResource(R.string.action_delete)) } },
            dismissButton = { TextButton(onClick = onCancelDelete) { Text(stringResource(R.string.action_cancel)) } },
        )
    }
}

@Composable
private fun UploadProgress(name: String) {
    Column(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Text(
            text = if (name.isEmpty()) stringResource(R.string.documents_preparing) else stringResource(R.string.documents_uploading, name),
            style = MaterialTheme.typography.bodyMedium,
            maxLines = 2,
            overflow = TextOverflow.Ellipsis,
        )
        LinearProgressIndicator(Modifier.fillMaxWidth())
    }
}

@Composable
private fun TypesHint(modifier: Modifier = Modifier) {
    Text(
        text = stringResource(R.string.documents_types_hint, DocumentLimits.MAX_FILE_BYTES / (1024 * 1024)),
        style = MaterialTheme.typography.bodySmall,
        color = MaterialTheme.colorScheme.onSurfaceVariant,
        modifier = modifier,
    )
}

/** The way into the academic assistant; it needs at least one ready document. */
@Composable
private fun AskCard(canAsk: Boolean, hasDocuments: Boolean, onAsk: () -> Unit) {
    Card(
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.secondaryContainer),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(stringResource(R.string.documents_ask_title), style = MaterialTheme.typography.titleMedium)
            Text(
                stringResource(if (canAsk || !hasDocuments) R.string.documents_ask_body else R.string.documents_ask_waiting),
                style = MaterialTheme.typography.bodyMedium,
            )
            Button(onClick = onAsk, enabled = canAsk) { Text(stringResource(R.string.documents_ask_action)) }
        }
    }
}

@Composable
private fun DocumentCard(document: Document, deleting: Boolean, onDelete: () -> Unit, modifier: Modifier = Modifier) {
    OutlinedCard(modifier.fillMaxWidth()) {
        Row(
            Modifier.padding(start = 16.dp, top = 12.dp, bottom = 12.dp, end = 4.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text(document.filename, style = MaterialTheme.typography.titleMedium, maxLines = 2, overflow = TextOverflow.Ellipsis)
                Text(document.metaLabel(), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                if (deleting) StatusLine(stringResource(R.string.documents_deleting), progress = true) else DocumentStatusLine(document)
            }
            IconButton(onClick = onDelete, enabled = !deleting) {
                Icon(
                    painterResource(R.drawable.ic_delete),
                    contentDescription = stringResource(R.string.documents_delete, document.filename),
                )
            }
        }
    }
}

@Composable
private fun DocumentStatusLine(document: Document) {
    when (document.status) {
        DocumentStatus.PROCESSING -> StatusLine(stringResource(R.string.documents_status_processing), progress = true)
        DocumentStatus.READY -> Text(
            stringResource(R.string.documents_status_ready),
            style = MaterialTheme.typography.labelLarge,
            color = MaterialTheme.colorScheme.tertiary,
        )
        DocumentStatus.UNKNOWN -> Text(
            stringResource(R.string.documents_status_unknown),
            style = MaterialTheme.typography.labelLarge,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        DocumentStatus.FAILED -> Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(
                stringResource(R.string.documents_status_failed),
                style = MaterialTheme.typography.labelLarge,
                color = MaterialTheme.colorScheme.error,
            )
            Text(
                document.errorMessage ?: stringResource(R.string.documents_failed_default),
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.error,
            )
        }
    }
}

@Composable
private fun StatusLine(text: String, progress: Boolean) {
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
        if (progress) CircularProgressIndicator(Modifier.size(14.dp), strokeWidth = 2.dp)
        Text(text, style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

/** "PDF · 12 pages · Nov 27, 2026": kind, pages when known, upload day. */
@Composable
private fun Document.metaLabel(): String {
    val kindLabel = stringResource(
        when (kind) {
            DocumentKind.PDF -> R.string.documents_kind_pdf
            DocumentKind.WORD -> R.string.documents_kind_word
            DocumentKind.EXCEL -> R.string.documents_kind_excel
            DocumentKind.IMAGE -> R.string.documents_kind_image
            DocumentKind.OTHER -> R.string.documents_kind_other
        },
    )
    val withPages = pageCount?.let { stringResource(R.string.documents_meta, kindLabel, pluralStringResource(R.plurals.documents_pages, it, it)) } ?: kindLabel
    val formatter = DateTimeFormatter.ofLocalizedDate(FormatStyle.MEDIUM).withLocale(LocalLocale.current.platformLocale)
    return stringResource(R.string.documents_meta, withPages, uploadedAt.format(formatter))
}

@Preview(showSystemUi = true)
@Composable
private fun DocumentListScreenPreview() {
    val now = LocalDateTime.now()
    SmartStudentTheme {
        DocumentListScreen(
            state = DocumentListUiState(
                documents = UiState.Success(
                    listOf(
                        Document("d3", "week-8-slides.pdf", DocumentKind.PDF, DocumentStatus.PROCESSING, uploadedAt = now),
                        Document("d2", "os-lecture-7.pdf", DocumentKind.PDF, DocumentStatus.READY, pageCount = 42, uploadedAt = now.minusDays(1)),
                        Document(
                            "d1", "scan.png", DocumentKind.IMAGE, DocumentStatus.FAILED,
                            errorMessage = "The image is larger than 20 megapixels.", uploadedAt = now.minusDays(2),
                        ),
                    ),
                ),
            ),
            onUpload = {},
            onAsk = {},
            onRetry = {},
        )
    }
}
