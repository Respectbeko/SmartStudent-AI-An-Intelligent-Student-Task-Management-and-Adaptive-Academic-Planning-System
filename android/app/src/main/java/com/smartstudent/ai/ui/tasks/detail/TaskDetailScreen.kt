package com.smartstudent.ai.ui.tasks.detail

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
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
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import com.smartstudent.ai.R
import com.smartstudent.ai.data.repository.sampleTasks
import com.smartstudent.ai.domain.model.Task
import com.smartstudent.ai.domain.model.TaskStatus
import com.smartstudent.ai.ui.common.UiState
import com.smartstudent.ai.ui.common.UiStateContent
import com.smartstudent.ai.ui.common.asString
import com.smartstudent.ai.ui.common.durationLabel
import com.smartstudent.ai.ui.common.formatDueDate
import com.smartstudent.ai.ui.common.label
import com.smartstudent.ai.ui.theme.SmartStudentTheme
import java.time.LocalDate

@Composable
fun TaskDetailRoute(
    onBack: () -> Unit,
    onEdit: (String) -> Unit,
    viewModel: TaskDetailViewModel = viewModel(factory = TaskDetailViewModel.Factory),
) {
    val state by viewModel.uiState.collectAsStateWithLifecycle()
    LaunchedEffect(state.deleted) {
        if (state.deleted) onBack()
    }
    TaskDetailScreen(
        state = state,
        onBack = onBack,
        onRetry = viewModel::retry,
        onEdit = onEdit,
        onSetStatus = viewModel::setStatus,
        onDelete = viewModel::delete,
        onActionErrorShown = viewModel::dismissActionError,
    )
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun TaskDetailScreen(
    state: TaskDetailUiState,
    onBack: () -> Unit,
    onRetry: () -> Unit,
    onEdit: (String) -> Unit,
    onSetStatus: (TaskStatus) -> Unit,
    onDelete: () -> Unit,
    onActionErrorShown: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val task = (state.task as? UiState.Success)?.data
    val actionsEnabled = task != null && !state.isWorking && !state.deleted
    var confirmDelete by rememberSaveable { mutableStateOf(false) }
    // The task is gone (deleted elsewhere, or a reload failed): there's nothing left to confirm.
    // Loading keeps the flag, so a dialog restored after process death comes back once the task loads.
    val taskGone = state.task is UiState.Empty || state.task is UiState.Error
    LaunchedEffect(taskGone) {
        if (taskGone) confirmDelete = false
    }

    val snackbarHostState = remember { SnackbarHostState() }
    val actionError = state.actionError?.asString()
    LaunchedEffect(actionError) {
        if (actionError != null) {
            snackbarHostState.showSnackbar(actionError)
            onActionErrorShown()
        }
    }

    Scaffold(
        modifier = modifier,
        topBar = {
            Column {
                TopAppBar(
                    title = { Text(stringResource(R.string.task_detail_title)) },
                    navigationIcon = {
                        IconButton(onClick = onBack) {
                            Icon(painterResource(R.drawable.ic_arrow_back), contentDescription = stringResource(R.string.action_back))
                        }
                    },
                    actions = {
                        if (task != null) {
                            IconButton(onClick = { onEdit(task.id) }, enabled = actionsEnabled) {
                                Icon(painterResource(R.drawable.ic_edit), contentDescription = stringResource(R.string.action_edit))
                            }
                            IconButton(onClick = { confirmDelete = true }, enabled = actionsEnabled) {
                                Icon(painterResource(R.drawable.ic_delete), contentDescription = stringResource(R.string.action_delete))
                            }
                        }
                    },
                )
                if (state.isWorking) LinearProgressIndicator(Modifier.fillMaxWidth())
            }
        },
        snackbarHost = { SnackbarHost(snackbarHostState) },
    ) { padding ->
        UiStateContent(
            state = state.task,
            emptyMessage = stringResource(R.string.task_not_found),
            onRetry = onRetry,
            modifier = Modifier.padding(padding),
        ) { loaded ->
            TaskDetailContent(loaded, actionsEnabled, onSetStatus)
        }
    }

    if (confirmDelete && task != null) {
        AlertDialog(
            onDismissRequest = { confirmDelete = false },
            title = { Text(stringResource(R.string.task_delete_title)) },
            text = { Text(stringResource(R.string.task_delete_message, task.title)) },
            confirmButton = {
                TextButton(onClick = { confirmDelete = false; onDelete() }) {
                    Text(stringResource(R.string.action_delete), color = MaterialTheme.colorScheme.error)
                }
            },
            dismissButton = { TextButton(onClick = { confirmDelete = false }) { Text(stringResource(R.string.action_cancel)) } },
        )
    }
}

@Composable
private fun TaskDetailContent(task: Task, actionsEnabled: Boolean, onSetStatus: (TaskStatus) -> Unit) {
    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Text(task.title, style = MaterialTheme.typography.headlineSmall)
        if (task.description.isNotBlank()) {
            Text(task.description, style = MaterialTheme.typography.bodyLarge)
        }
        HorizontalDivider()
        DetailRow(stringResource(R.string.task_detail_course), task.course.ifBlank { stringResource(R.string.task_no_course) })
        DetailRow(
            stringResource(R.string.task_detail_due),
            task.dueAt?.let { formatDueDate(it, task.dueDateOnly) } ?: stringResource(R.string.task_no_deadline),
        )
        DetailRow(stringResource(R.string.task_detail_priority), task.priority.label())
        DetailRow(
            stringResource(R.string.task_detail_estimate),
            task.estimatedMinutes?.let { durationLabel(it.toLong()) } ?: stringResource(R.string.task_no_estimate),
        )
        DetailRow(stringResource(R.string.task_detail_status), task.status.label())
        Spacer(Modifier.height(8.dp))
        StatusActions(task.status, actionsEnabled, onSetStatus)
    }
}

@Composable
private fun StatusActions(status: TaskStatus, enabled: Boolean, onSetStatus: (TaskStatus) -> Unit) {
    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        when (status) {
            TaskStatus.TODO, TaskStatus.IN_PROGRESS -> {
                Button(onClick = { onSetStatus(TaskStatus.DONE) }, enabled = enabled, modifier = Modifier.fillMaxWidth()) {
                    Text(stringResource(R.string.task_action_mark_done))
                }
                if (status == TaskStatus.TODO) {
                    OutlinedButton(onClick = { onSetStatus(TaskStatus.IN_PROGRESS) }, enabled = enabled, modifier = Modifier.fillMaxWidth()) {
                        Text(stringResource(R.string.task_action_start))
                    }
                }
            }
            TaskStatus.DONE -> {
                OutlinedButton(onClick = { onSetStatus(TaskStatus.TODO) }, enabled = enabled, modifier = Modifier.fillMaxWidth()) {
                    Text(stringResource(R.string.task_action_reopen))
                }
            }
        }
    }
}

@Composable
private fun DetailRow(label: String, value: String) {
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(16.dp)) {
        Text(label, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Text(value, style = MaterialTheme.typography.bodyMedium, textAlign = TextAlign.End, modifier = Modifier.weight(1f))
    }
}

@Preview(showSystemUi = true)
@Composable
private fun TaskDetailScreenPreview() {
    SmartStudentTheme {
        TaskDetailScreen(
            state = TaskDetailUiState(task = UiState.Success(sampleTasks(LocalDate.now()).first())),
            onBack = {},
            onRetry = {},
            onEdit = {},
            onSetStatus = {},
            onDelete = {},
            onActionErrorShown = {},
        )
    }
}
