package com.smartstudent.ai.ui.dashboard

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.Icon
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
import com.smartstudent.ai.ui.common.TaskCard
import com.smartstudent.ai.ui.common.UiState
import com.smartstudent.ai.ui.common.UiStateContent
import com.smartstudent.ai.ui.theme.SmartStudentTheme
import java.time.LocalDate
import java.time.LocalDateTime

@Composable
fun DashboardRoute(
    onTaskClick: (String) -> Unit,
    onOpenAssistant: () -> Unit,
    viewModel: DashboardViewModel = viewModel(factory = DashboardViewModel.Factory),
) {
    val state by viewModel.uiState.collectAsStateWithLifecycle()
    DashboardScreen(
        state = state,
        onRetry = viewModel::retry,
        onTaskClick = onTaskClick,
        onOpenAssistant = onOpenAssistant,
    )
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun DashboardScreen(
    state: UiState<DashboardSummary>,
    onRetry: () -> Unit,
    onTaskClick: (String) -> Unit,
    onOpenAssistant: () -> Unit,
    modifier: Modifier = Modifier,
) {
    Scaffold(
        modifier = modifier,
        topBar = {
            TopAppBar(
                title = {
                    Column {
                        Text(stringResource(R.string.dashboard_greeting))
                        Text(
                            text = stringResource(R.string.dashboard_subtitle),
                            style = MaterialTheme.typography.bodyMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                },
            )
        },
    ) { padding ->
        UiStateContent(
            state = state,
            emptyMessage = stringResource(R.string.dashboard_empty),
            onRetry = onRetry,
            modifier = Modifier.padding(padding),
        ) { summary ->
            LazyColumn(
                modifier = Modifier.fillMaxSize(),
                contentPadding = PaddingValues(16.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                item {
                    Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                        StatCard(stringResource(R.string.dashboard_due_today), summary.dueToday, Modifier.weight(1f))
                        StatCard(
                            label = stringResource(R.string.dashboard_overdue),
                            value = summary.overdue,
                            modifier = Modifier.weight(1f),
                            highlight = summary.overdue > 0,
                        )
                        StatCard(stringResource(R.string.dashboard_completed), summary.completed, Modifier.weight(1f))
                    }
                }
                item {
                    Text(
                        text = stringResource(R.string.dashboard_upcoming),
                        style = MaterialTheme.typography.titleMedium,
                        modifier = Modifier.padding(top = 8.dp),
                    )
                }
                if (summary.upcoming.isEmpty()) {
                    item {
                        Text(
                            text = stringResource(R.string.dashboard_no_upcoming),
                            style = MaterialTheme.typography.bodyMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
                items(summary.upcoming, key = { it.id }) { task ->
                    TaskCard(task = task, onClick = { onTaskClick(task.id) })
                }
                item {
                    FilledTonalButton(onClick = onOpenAssistant, modifier = Modifier.fillMaxWidth()) {
                        Icon(painterResource(R.drawable.ic_chat), contentDescription = null, Modifier.size(18.dp))
                        Spacer(Modifier.width(8.dp))
                        Text(stringResource(R.string.dashboard_ask_assistant))
                    }
                }
            }
        }
    }
}

@Composable
private fun StatCard(label: String, value: Int, modifier: Modifier = Modifier, highlight: Boolean = false) {
    val colors = MaterialTheme.colorScheme
    Card(
        modifier = modifier,
        colors = CardDefaults.cardColors(
            containerColor = if (highlight) colors.errorContainer else colors.surfaceContainerHigh,
            contentColor = if (highlight) colors.onErrorContainer else colors.onSurface,
        ),
    ) {
        Column(Modifier.padding(12.dp)) {
            Text(value.toString(), style = MaterialTheme.typography.headlineMedium)
            Text(label, style = MaterialTheme.typography.labelMedium)
        }
    }
}

@Preview(showSystemUi = true)
@Composable
private fun DashboardScreenPreview() {
    val today = LocalDate.now()
    SmartStudentTheme {
        DashboardScreen(
            state = UiState.Success(summarize(sampleTasks(today), LocalDateTime.now())),
            onRetry = {},
            onTaskClick = {},
            onOpenAssistant = {},
        )
    }
}
