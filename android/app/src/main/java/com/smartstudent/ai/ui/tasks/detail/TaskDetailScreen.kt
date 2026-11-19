package com.smartstudent.ai.ui.tasks.detail

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import com.smartstudent.ai.R
import com.smartstudent.ai.data.repository.sampleTasks
import com.smartstudent.ai.domain.model.Task
import com.smartstudent.ai.ui.common.UiState
import com.smartstudent.ai.ui.common.UiStateContent
import com.smartstudent.ai.ui.common.formatDueDate
import com.smartstudent.ai.ui.common.label
import com.smartstudent.ai.ui.theme.SmartStudentTheme
import java.time.LocalDate

@Composable
fun TaskDetailRoute(
    onBack: () -> Unit,
    viewModel: TaskDetailViewModel = viewModel(factory = TaskDetailViewModel.Factory),
) {
    val state by viewModel.uiState.collectAsStateWithLifecycle()
    TaskDetailScreen(state = state, onBack = onBack, onRetry = viewModel::retry)
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun TaskDetailScreen(
    state: UiState<Task>,
    onBack: () -> Unit,
    onRetry: () -> Unit,
    modifier: Modifier = Modifier,
) {
    Scaffold(
        modifier = modifier,
        topBar = {
            TopAppBar(
                title = { Text(stringResource(R.string.task_detail_title)) },
                navigationIcon = {
                    IconButton(onClick = onBack) {
                        Icon(
                            painterResource(R.drawable.ic_arrow_back),
                            contentDescription = stringResource(R.string.action_back),
                        )
                    }
                },
            )
        },
    ) { padding ->
        UiStateContent(
            state = state,
            emptyMessage = stringResource(R.string.task_not_found),
            onRetry = onRetry,
            modifier = Modifier.padding(padding),
        ) { task ->
            Column(
                modifier = Modifier
                    .fillMaxSize()
                    .verticalScroll(rememberScrollState())
                    .padding(16.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                Text(task.title, style = MaterialTheme.typography.headlineSmall)
                Text(task.description, style = MaterialTheme.typography.bodyLarge)
                HorizontalDivider()
                DetailRow(stringResource(R.string.task_detail_course), task.course)
                DetailRow(stringResource(R.string.task_detail_due), task.dueAt?.let { formatDueDate(it, task.dueDateOnly) } ?: stringResource(R.string.task_no_deadline))
                DetailRow(stringResource(R.string.task_detail_priority), task.priority.label())
                DetailRow(stringResource(R.string.task_detail_status), task.status.label())
            }
        }
    }
}

@Composable
private fun DetailRow(label: String, value: String) {
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
        Text(label, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Text(value, style = MaterialTheme.typography.bodyMedium)
    }
}

@Preview(showSystemUi = true)
@Composable
private fun TaskDetailScreenPreview() {
    SmartStudentTheme {
        TaskDetailScreen(
            state = UiState.Success(sampleTasks(LocalDate.now()).first()),
            onBack = {},
            onRetry = {},
        )
    }
}
