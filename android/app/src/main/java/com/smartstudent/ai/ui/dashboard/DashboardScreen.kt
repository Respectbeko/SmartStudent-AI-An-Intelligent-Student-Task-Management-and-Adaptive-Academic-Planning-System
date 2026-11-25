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
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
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
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.LifecycleResumeEffect
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import com.smartstudent.ai.R
import com.smartstudent.ai.data.repository.sampleTasks
import com.smartstudent.ai.domain.model.StudySession
import com.smartstudent.ai.ui.common.TaskCard
import com.smartstudent.ai.ui.common.UiState
import com.smartstudent.ai.ui.common.UiStateContent
import com.smartstudent.ai.ui.common.UserMessage
import com.smartstudent.ai.ui.common.asString
import com.smartstudent.ai.ui.plan.SessionCard
import com.smartstudent.ai.ui.theme.SmartStudentTheme
import java.time.LocalDate
import java.time.LocalDateTime

@Composable
fun DashboardRoute(
    onTaskClick: (String) -> Unit,
    onOpenAssistant: () -> Unit,
    onOpenStudyPlan: () -> Unit = {},
    viewModel: DashboardViewModel = viewModel(factory = DashboardViewModel.Factory),
) {
    val state by viewModel.uiState.collectAsStateWithLifecycle()
    val signOutError by viewModel.signOutError.collectAsStateWithLifecycle()
    val todayPlan by viewModel.todayPlan.collectAsStateWithLifecycle()
    // Each time the dashboard is shown, so a plan confirmed on the Plan tab shows on return.
    LifecycleResumeEffect(viewModel) {
        viewModel.loadTodayPlan()
        onPauseOrDispose {}
    }
    DashboardScreen(
        state = state,
        todayPlan = todayPlan,
        onRetry = viewModel::retry,
        onTaskClick = onTaskClick,
        onOpenAssistant = onOpenAssistant,
        onOpenStudyPlan = onOpenStudyPlan,
        onSignOut = viewModel::signOut,
        signOutError = signOutError,
        onSignOutErrorShown = viewModel::dismissSignOutError,
    )
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun DashboardScreen(
    state: UiState<DashboardSummary>,
    onRetry: () -> Unit,
    onTaskClick: (String) -> Unit,
    onOpenAssistant: () -> Unit,
    onSignOut: () -> Unit,
    modifier: Modifier = Modifier,
    onOpenStudyPlan: () -> Unit = {},
    todayPlan: UiState<List<StudySession>> = UiState.Empty,
    signOutError: UserMessage? = null,
    onSignOutErrorShown: () -> Unit = {},
) {
    var confirmSignOut by rememberSaveable { mutableStateOf(false) }
    val snackbarHostState = remember { SnackbarHostState() }
    val signOutErrorText = signOutError?.asString()
    LaunchedEffect(signOutErrorText) {
        if (signOutErrorText != null) {
            snackbarHostState.showSnackbar(signOutErrorText)
            onSignOutErrorShown()
        }
    }

    Scaffold(
        modifier = modifier,
        snackbarHost = { SnackbarHost(snackbarHostState) },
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
                actions = {
                    IconButton(onClick = { confirmSignOut = true }) {
                        Icon(painterResource(R.drawable.ic_logout), contentDescription = stringResource(R.string.dashboard_sign_out))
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
                todayPlanItems(todayPlan, onSessionClick = onTaskClick)
                item {
                    FilledTonalButton(onClick = onOpenStudyPlan, modifier = Modifier.fillMaxWidth()) {
                        Icon(painterResource(R.drawable.ic_plan), contentDescription = null, Modifier.size(18.dp))
                        Spacer(Modifier.width(8.dp))
                        Text(stringResource(R.string.dashboard_plan_study))
                    }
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

    if (confirmSignOut) {
        AlertDialog(
            onDismissRequest = { confirmSignOut = false },
            title = { Text(stringResource(R.string.dashboard_sign_out_title)) },
            text = { Text(stringResource(R.string.dashboard_sign_out_message)) },
            confirmButton = {
                TextButton(onClick = { confirmSignOut = false; onSignOut() }) { Text(stringResource(R.string.dashboard_sign_out)) }
            },
            dismissButton = {
                TextButton(onClick = { confirmSignOut = false }) { Text(stringResource(R.string.action_cancel)) }
            },
        )
    }
}

/** Today's study sessions; nothing while loading or without a confirmed plan (the plan button is below). */
private fun LazyListScope.todayPlanItems(todayPlan: UiState<List<StudySession>>, onSessionClick: (String) -> Unit) {
    if (todayPlan is UiState.Loading || todayPlan is UiState.Empty) return
    item(key = "today-plan-title") {
        Text(
            text = stringResource(R.string.dashboard_today_plan),
            style = MaterialTheme.typography.titleMedium,
            modifier = Modifier.padding(top = 8.dp).semantics { heading() },
        )
    }
    when (todayPlan) {
        is UiState.Error -> item(key = "today-plan-error") {
            Text(
                text = stringResource(R.string.dashboard_today_plan_error, todayPlan.message.asString()),
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.error,
            )
        }
        is UiState.Success -> {
            if (todayPlan.data.isEmpty()) {
                item(key = "today-plan-none") {
                    Text(
                        text = stringResource(R.string.dashboard_today_plan_none),
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
            items(todayPlan.data, key = { "session-${it.id}" }) { session ->
                SessionCard(session, onClick = session.taskId?.let { id -> { onSessionClick(id) } })
            }
        }
        UiState.Loading, UiState.Empty -> Unit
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
            todayPlan = UiState.Success(
                listOf(StudySession("s1", "1", "Read chapter 4", today.atTime(15, 0), today.atTime(16, 30), "Due first.")),
            ),
            onRetry = {},
            onTaskClick = {},
            onOpenAssistant = {},
            onSignOut = {},
        )
    }
}
