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
import androidx.compose.material3.ExtendedFloatingActionButton
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.CustomAccessibilityAction
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.customActions
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import com.smartstudent.ai.R
import com.smartstudent.ai.data.repository.sampleTasks
import com.smartstudent.ai.ui.common.MessageView
import com.smartstudent.ai.ui.common.TaskCard
import com.smartstudent.ai.ui.common.UiState
import com.smartstudent.ai.ui.common.UiStateContent
import com.smartstudent.ai.ui.common.asString
import com.smartstudent.ai.ui.theme.SmartStudentTheme
import java.time.LocalDate

@Composable
fun TaskListRoute(
    onTaskClick: (String) -> Unit,
    onAddTask: () -> Unit,
    viewModel: TaskListViewModel = viewModel(factory = TaskListViewModel.Factory),
) {
    val state by viewModel.uiState.collectAsStateWithLifecycle()
    TaskListScreen(
        state = state,
        onFilterSelected = viewModel::onFilterSelected,
        onRetry = viewModel::retry,
        onRefresh = viewModel::refresh,
        onRefreshErrorShown = viewModel::dismissRefreshError,
        onTaskClick = onTaskClick,
        onAddTask = onAddTask,
    )
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun TaskListScreen(
    state: TaskListUiState,
    onFilterSelected: (TaskFilter) -> Unit,
    onRetry: () -> Unit,
    onTaskClick: (String) -> Unit,
    onAddTask: () -> Unit,
    modifier: Modifier = Modifier,
    onRefresh: () -> Unit = {},
    onRefreshErrorShown: () -> Unit = {},
) {
    val snackbarHostState = remember { SnackbarHostState() }
    val refreshError = state.refreshError?.asString()
    LaunchedEffect(refreshError) {
        if (refreshError != null) {
            snackbarHostState.showSnackbar(refreshError)
            onRefreshErrorShown()
        }
    }

    Scaffold(
        modifier = modifier,
        topBar = { TopAppBar(title = { Text(stringResource(R.string.tasks_title)) }) },
        snackbarHost = { SnackbarHost(snackbarHostState) },
        floatingActionButton = {
            val addLabel = stringResource(R.string.tasks_add)
            ExtendedFloatingActionButton(
                onClick = onAddTask,
                // The FAB keeps its text out of the semantics tree, so name it explicitly for TalkBack.
                modifier = Modifier.semantics { contentDescription = addLabel },
                icon = { Icon(painterResource(R.drawable.ic_add), contentDescription = null) },
                text = { Text(addLabel) },
            )
        },
    ) { padding ->
        Column(Modifier.padding(padding).fillMaxSize()) {
            TaskFilterRow(
                selected = state.filter,
                onFilterSelected = onFilterSelected,
                modifier = Modifier.padding(horizontal = 16.dp),
            )
            val emptyMessage = stringResource(R.string.tasks_empty)
            val refreshLabel = stringResource(R.string.tasks_refresh)
            UiStateContent(
                // An empty list can be pulled too (to check for new tasks), so it's drawn inside the list below.
                state = state.tasks.let { if (it is UiState.Empty) UiState.Success(emptyList()) else it },
                emptyMessage = emptyMessage,
                onRetry = onRetry,
            ) { tasks ->
                // TalkBack users can't easily pull, so the list offers the same refresh as an action. It goes on the
                // nodes TalkBack focuses (each card, the empty message): its actions menu lists only the focused node's
                // actions, and it never focuses the list container, which has no text and isn't clickable.
                val refreshAction = Modifier.semantics {
                    customActions = listOf(CustomAccessibilityAction(refreshLabel) { onRefresh(); true })
                }
                PullToRefreshBox(
                    isRefreshing = state.isRefreshing,
                    onRefresh = onRefresh,
                ) {
                    LazyColumn(
                        modifier = Modifier.fillMaxSize(),
                        // Extra bottom space so the last card isn't hidden behind the FAB.
                        contentPadding = PaddingValues(start = 16.dp, top = 16.dp, end = 16.dp, bottom = 96.dp),
                        verticalArrangement = Arrangement.spacedBy(12.dp),
                    ) {
                        if (tasks.isEmpty()) {
                            // fillParentMaxSize leaves out the content padding, so the message fills the list exactly and nothing scrolls.
                            item(key = "empty") {
                                MessageView(
                                    emptyMessage,
                                    // Merging makes the message one node that TalkBack focuses, so the action is on it.
                                    Modifier.fillParentMaxSize().semantics(mergeDescendants = true) {}.then(refreshAction),
                                )
                            }
                        }
                        items(tasks, key = { it.id }) { task ->
                            TaskCard(task = task, onClick = { onTaskClick(task.id) }, modifier = refreshAction)
                        }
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
            onAddTask = {},
        )
    }
}
