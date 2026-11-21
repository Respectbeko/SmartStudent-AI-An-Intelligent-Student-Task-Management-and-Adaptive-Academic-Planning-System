package com.smartstudent.ai.ui.tasks

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import com.smartstudent.ai.R
import com.smartstudent.ai.data.repository.sampleTasks
import com.smartstudent.ai.ui.common.TaskCard
import com.smartstudent.ai.ui.common.UiState
import com.smartstudent.ai.ui.common.UiStateContent
import com.smartstudent.ai.ui.theme.SmartStudentTheme
import java.time.LocalDate

@Composable
fun TaskListRoute(
    onTaskClick: (String) -> Unit,
    viewModel: TaskListViewModel = viewModel(factory = TaskListViewModel.Factory),
) {
    val state by viewModel.uiState.collectAsStateWithLifecycle()
    TaskListScreen(
        state = state,
        onFilterSelected = viewModel::onFilterSelected,
        onRetry = viewModel::retry,
        onTaskClick = onTaskClick,
    )
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun TaskListScreen(
    state: TaskListUiState,
    onFilterSelected: (TaskFilter) -> Unit,
    onRetry: () -> Unit,
    onTaskClick: (String) -> Unit,
    modifier: Modifier = Modifier,
) {
    Scaffold(
        modifier = modifier,
        topBar = { TopAppBar(title = { Text(stringResource(R.string.tasks_title)) }) },
    ) { padding ->
        Column(Modifier.padding(padding).fillMaxSize()) {
            TaskFilterRow(
                selected = state.filter,
                onFilterSelected = onFilterSelected,
                modifier = Modifier.padding(horizontal = 16.dp),
            )
            UiStateContent(
                state = state.tasks,
                emptyMessage = stringResource(R.string.tasks_empty),
                onRetry = onRetry,
            ) { tasks ->
                LazyColumn(
                    contentPadding = PaddingValues(16.dp),
                    verticalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    items(tasks, key = { it.id }) { task ->
                        TaskCard(task = task, onClick = { onTaskClick(task.id) })
                    }
                }
            }
        }
    }
}

@Composable
private fun TaskFilterRow(
    selected: TaskFilter,
    onFilterSelected: (TaskFilter) -> Unit,
    modifier: Modifier = Modifier,
) {
    Row(modifier, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        TaskFilter.entries.forEach { filter ->
            FilterChip(
                selected = filter == selected,
                onClick = { onFilterSelected(filter) },
                label = {
                    Text(
                        stringResource(
                            when (filter) {
                                TaskFilter.ALL -> R.string.tasks_filter_all
                                TaskFilter.OPEN -> R.string.tasks_filter_open
                                TaskFilter.DONE -> R.string.tasks_filter_done
                            },
                        ),
                    )
                },
            )
        }
    }
}

@Preview(showSystemUi = true)
@Composable
private fun TaskListScreenPreview() {
    SmartStudentTheme {
        TaskListScreen(
            state = TaskListUiState(tasks = UiState.Success(sampleTasks(LocalDate.now()))),
            onFilterSelected = {},
            onRetry = {},
            onTaskClick = {},
        )
    }
}
