package com.smartstudent.ai.ui.plan

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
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
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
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
import androidx.compose.ui.semantics.CustomAccessibilityAction
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.customActions
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import com.smartstudent.ai.R
import com.smartstudent.ai.data.repository.sampleTasks
import com.smartstudent.ai.domain.model.StudyPlan
import com.smartstudent.ai.domain.model.StudyPlanStatus
import com.smartstudent.ai.domain.model.StudySession
import com.smartstudent.ai.domain.model.Task
import com.smartstudent.ai.domain.model.UnscheduledTask
import com.smartstudent.ai.ui.common.UiState
import com.smartstudent.ai.ui.common.MessageView
import com.smartstudent.ai.ui.common.UiStateContent
import com.smartstudent.ai.ui.common.asString
import com.smartstudent.ai.ui.theme.SmartStudentTheme
import java.time.LocalDate
import java.time.format.DateTimeFormatter

@Composable
fun StudyPlanRoute(
    startedJobId: String?,
    onStartedJobHandled: () -> Unit,
    onCreatePlan: () -> Unit,
    onEditAvailability: () -> Unit,
    onOpenTask: (String) -> Unit,
    viewModel: StudyPlanViewModel = viewModel(factory = StudyPlanViewModel.Factory),
) {
    // The create screen hands over the planner's job id through the navigation entry.
    LaunchedEffect(startedJobId) {
        if (startedJobId != null) {
            viewModel.onGenerationStarted(startedJobId)
            onStartedJobHandled()
        }
    }
    val state by viewModel.uiState.collectAsStateWithLifecycle()
    StudyPlanScreen(
        state = state,
        actions = StudyPlanActions(
            onCreatePlan = onCreatePlan,
            onEditAvailability = onEditAvailability,
            onOpenTask = onOpenTask,
            onConfirm = viewModel::confirm,
            onDiscard = viewModel::discard,
            onRetry = viewModel::retry,
            onRefresh = viewModel::refresh,
            onMessageShown = viewModel::dismissMessage,
            onNoticeShown = viewModel::dismissNotice,
        ),
    )
}

/** Callbacks for [StudyPlanScreen]. */
data class StudyPlanActions(
    val onCreatePlan: () -> Unit = {},
    val onEditAvailability: () -> Unit = {},
    val onOpenTask: (String) -> Unit = {},
    val onConfirm: () -> Unit = {},
    val onDiscard: () -> Unit = {},
    val onRetry: () -> Unit = {},
    val onRefresh: () -> Unit = {},
    val onMessageShown: () -> Unit = {},
    val onNoticeShown: () -> Unit = {},
)

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun StudyPlanScreen(state: StudyPlanUiState, actions: StudyPlanActions, modifier: Modifier = Modifier) {
    var confirmDiscard by rememberSaveable { mutableStateOf(false) }
    val snackbarHostState = remember { SnackbarHostState() }
    val message = state.message?.asString()
    LaunchedEffect(message) {
        if (message != null) {
            snackbarHostState.showSnackbar(message)
            actions.onMessageShown()
        }
    }
    val notice = state.notice?.let {
        stringResource(if (it == PlanNotice.CONFIRMED) R.string.plan_notice_confirmed else R.string.plan_notice_discarded)
    }
    LaunchedEffect(notice) {
        if (notice != null) {
            snackbarHostState.showSnackbar(notice)
            actions.onNoticeShown()
        }
    }

    val reviewing = state.proposal as? UiState.Success
    Scaffold(
        modifier = modifier,
        topBar = {
            TopAppBar(
                title = { Text(stringResource(R.string.plan_title)) },
                actions = {
                    IconButton(onClick = actions.onEditAvailability) {
                        Icon(painterResource(R.drawable.ic_schedule), contentDescription = stringResource(R.string.plan_free_times))
                    }
                },
            )
        },
        snackbarHost = { SnackbarHost(snackbarHostState) },
        floatingActionButton = {
            if (state.canStartNew) {
                val label = stringResource(R.string.plan_new)
                ExtendedFloatingActionButton(
                    onClick = actions.onCreatePlan,
                    // The FAB keeps its text out of the semantics tree, so name it explicitly for TalkBack.
                    modifier = Modifier.semantics { contentDescription = label },
                    icon = { Icon(painterResource(R.drawable.ic_add), contentDescription = null) },
                    text = { Text(label) },
                )
            }
        },
        bottomBar = {
            if (reviewing != null) {
                ProposalActions(
                    busy = state.isBusy,
                    onDiscard = { confirmDiscard = true },
                    onConfirm = actions.onConfirm,
                )
            }
        },
    ) { padding ->
        val contentModifier = Modifier.padding(padding)
        when {
            state.isGenerating -> GeneratingView(contentModifier)
            state.proposal != null -> UiStateContent(
                state = state.proposal,
                emptyMessage = "",
                onRetry = actions.onRetry,
                modifier = contentModifier,
            ) { view ->
                PlanList(view, state.deadlinesUnavailable, actions, header = { item(key = "banner") { ProposalBanner() } })
            }
            else -> CurrentPlan(state, actions, contentModifier)
        }
    }

    // Closes by itself when the suggestion is gone (confirmed, discarded or expired).
    if (confirmDiscard && reviewing != null) {
        AlertDialog(
            onDismissRequest = { confirmDiscard = false },
            title = { Text(stringResource(R.string.plan_discard_title)) },
            text = { Text(stringResource(R.string.plan_discard_message)) },
            confirmButton = {
                TextButton(onClick = { confirmDiscard = false; actions.onDiscard() }) { Text(stringResource(R.string.action_discard)) }
            },
            dismissButton = {
                TextButton(onClick = { confirmDiscard = false }) { Text(stringResource(R.string.action_cancel)) }
            },
        )
    }
}

/** The confirmed plan, or the empty message when there's none. Both can be pulled to look for a newer plan. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun CurrentPlan(state: StudyPlanUiState, actions: StudyPlanActions, modifier: Modifier = Modifier) {
    val emptyMessage = stringResource(R.string.plan_empty)
    UiStateContent(
        // No plan can be pulled too (one may have been confirmed on another device), so it's drawn inside the list.
        state = state.current.let { if (it is UiState.Empty) UiState.Success(null) else it },
        emptyMessage = emptyMessage,
        onRetry = actions.onRetry,
        modifier = modifier,
    ) { view ->
        PullToRefreshBox(isRefreshing = state.isRefreshing, onRefresh = actions.onRefresh) {
            if (view == null) {
                val refreshLabel = stringResource(R.string.plan_refresh)
                LazyColumn(Modifier.fillMaxSize()) {
                    item(key = "empty") {
                        MessageView(
                            emptyMessage,
                            Modifier.fillParentMaxSize()
                                .semantics(mergeDescendants = true) {}
                                .refreshAction(refreshLabel, actions.onRefresh),
                        )
                    }
                }
            } else {
                PlanList(view, state.deadlinesUnavailable, actions, onRefresh = actions.onRefresh)
            }
        }
    }
}

/**
 * TalkBack users can't easily pull, so the same refresh is offered as an action on the nodes TalkBack focuses
 * (as on the task list). Without [onRefresh] it adds nothing.
 */
private fun Modifier.refreshAction(label: String, onRefresh: (() -> Unit)?): Modifier =
    if (onRefresh == null) this else semantics { customActions = listOf(CustomAccessibilityAction(label) { onRefresh(); true }) }

@Composable
private fun GeneratingView(modifier: Modifier = Modifier) {
    Column(
        modifier = modifier.fillMaxSize().padding(32.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp, Alignment.CenterVertically),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        CircularProgressIndicator()
        Text(stringResource(R.string.plan_generating), style = MaterialTheme.typography.titleMedium, textAlign = TextAlign.Center)
        Text(
            stringResource(R.string.plan_generating_hint),
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            textAlign = TextAlign.Center,
        )
    }
}

@Composable
private fun ProposalActions(busy: Boolean, onDiscard: () -> Unit, onConfirm: () -> Unit) {
    Surface(tonalElevation = 3.dp) {
        Column(Modifier.navigationBarsPadding()) {
            if (busy) LinearProgressIndicator(Modifier.fillMaxWidth())
            Row(
                modifier = Modifier.fillMaxWidth().padding(16.dp),
                horizontalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                OutlinedButton(onClick = onDiscard, enabled = !busy, modifier = Modifier.weight(1f)) {
                    Text(stringResource(R.string.action_discard))
                }
                Button(onClick = onConfirm, enabled = !busy, modifier = Modifier.weight(1f)) {
                    Text(stringResource(R.string.plan_confirm))
                }
            }
        }
    }
}

@Composable
private fun ProposalBanner() {
    Card(
        colors = CardDefaults.cardColors(
            containerColor = MaterialTheme.colorScheme.tertiaryContainer,
            contentColor = MaterialTheme.colorScheme.onTertiaryContainer,
        ),
    ) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text(stringResource(R.string.plan_proposal_title), style = MaterialTheme.typography.titleMedium)
            Text(stringResource(R.string.plan_proposal_hint), style = MaterialTheme.typography.bodyMedium)
        }
    }
}

private val dayFormatter: DateTimeFormatter = DateTimeFormatter.ofPattern("EEEE, MMM d")
private val timeFormatter: DateTimeFormatter = DateTimeFormatter.ofPattern("HH:mm")
private val periodFormatter: DateTimeFormatter = DateTimeFormatter.ofPattern("MMM d")

@Composable
private fun PlanList(
    view: PlanView,
    deadlinesUnavailable: Boolean,
    actions: StudyPlanActions,
    header: LazyListScope.() -> Unit = {},
    onRefresh: (() -> Unit)? = null,
) {
    val plan = view.plan
    val itemModifier = Modifier.refreshAction(stringResource(R.string.plan_refresh), onRefresh)
    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        // Extra bottom space so the last card isn't hidden behind the FAB.
        contentPadding = PaddingValues(start = 16.dp, top = 16.dp, end = 16.dp, bottom = 96.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        header()
        plan.period?.let { period ->
            item(key = "period") {
                Text(
                    stringResource(R.string.plan_period, period.start.format(periodFormatter), period.endInclusive.format(periodFormatter)),
                    style = MaterialTheme.typography.titleMedium,
                    modifier = itemModifier,
                )
            }
        }
        plan.summary?.let { summary ->
            item(key = "summary") { Text(summary, style = MaterialTheme.typography.bodyMedium, modifier = itemModifier) }
        }
        if (deadlinesUnavailable) {
            item(key = "deadlines-error") {
                Text(
                    stringResource(R.string.plan_deadlines_unavailable),
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.error,
                )
            }
        }
        if (plan.unscheduled.isNotEmpty()) {
            item(key = "unscheduled") { UnscheduledCard(plan.unscheduled) }
        }
        if (plan.sessions.isEmpty()) {
            item(key = "no-sessions") {
                Text(
                    stringResource(R.string.plan_no_sessions),
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
        view.days.forEach { day ->
            item(key = "day-${day.date}") { DayHeader(day.date) }
            items(day.deadlines, key = { "deadline-${day.date}-${it.id}" }) { task ->
                DeadlineRow(task, onClick = { actions.onOpenTask(task.id) }, modifier = itemModifier)
            }
            items(day.sessions, key = { "session-${it.id}" }) { session ->
                SessionCard(session, onClick = session.taskId?.let { id -> { actions.onOpenTask(id) } }, modifier = itemModifier)
            }
        }
    }
}

@Composable
private fun DayHeader(date: LocalDate) {
    val today = LocalDate.now()
    val label = when (date) {
        today -> stringResource(R.string.plan_day_today, date.format(dayFormatter))
        today.plusDays(1) -> stringResource(R.string.plan_day_tomorrow, date.format(dayFormatter))
        else -> date.format(dayFormatter)
    }
    Text(
        text = label,
        style = MaterialTheme.typography.titleSmall,
        color = MaterialTheme.colorScheme.primary,
        modifier = Modifier.padding(top = 8.dp).semantics { heading() },
    )
}

@Composable
private fun DeadlineRow(task: Task, onClick: () -> Unit, modifier: Modifier = Modifier) {
    val due = task.dueAt ?: return
    val text = if (task.dueDateOnly) {
        stringResource(R.string.plan_deadline_date_only, task.title)
    } else {
        stringResource(R.string.plan_deadline, due.format(timeFormatter), task.title)
    }
    Card(
        onClick = onClick,
        colors = CardDefaults.cardColors(
            containerColor = MaterialTheme.colorScheme.errorContainer,
            contentColor = MaterialTheme.colorScheme.onErrorContainer,
        ),
        modifier = modifier.fillMaxWidth(),
    ) {
        Text(text, style = MaterialTheme.typography.bodyMedium, modifier = Modifier.padding(horizontal = 16.dp, vertical = 10.dp))
    }
}

@Composable
internal fun SessionCard(session: StudySession, onClick: (() -> Unit)?, modifier: Modifier = Modifier) {
    val content: @Composable () -> Unit = {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text(
                stringResource(
                    R.string.plan_session_time,
                    session.start.format(timeFormatter),
                    session.end.format(timeFormatter),
                    durationLabel(session.minutes),
                ),
                style = MaterialTheme.typography.labelLarge,
                color = MaterialTheme.colorScheme.primary,
            )
            Text(session.title, style = MaterialTheme.typography.titleMedium)
            session.rationale?.let {
                Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
    }
    if (onClick != null) {
        Card(onClick = onClick, modifier = modifier.fillMaxWidth()) { content() }
    } else {
        Card(modifier = modifier.fillMaxWidth()) { content() }
    }
}

@Composable
private fun durationLabel(minutes: Long): String {
    val hours = (minutes / 60).toInt()
    val rest = (minutes % 60).toInt()
    return when {
        hours == 0 -> pluralStringResource(R.plurals.plan_minutes, rest, rest)
        rest == 0 -> pluralStringResource(R.plurals.plan_hours, hours, hours)
        else -> stringResource(R.string.plan_hours_minutes, hours, rest)
    }
}

@Composable
private fun UnscheduledCard(unscheduled: List<UnscheduledTask>) {
    Card(
        colors = CardDefaults.cardColors(
            containerColor = MaterialTheme.colorScheme.secondaryContainer,
            contentColor = MaterialTheme.colorScheme.onSecondaryContainer,
        ),
    ) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(
                pluralStringResource(R.plurals.plan_unscheduled_title, unscheduled.size, unscheduled.size),
                style = MaterialTheme.typography.titleSmall,
            )
            unscheduled.forEach { task ->
                Column {
                    Text(task.title, style = MaterialTheme.typography.bodyMedium)
                    task.reason?.let { Text(it, style = MaterialTheme.typography.bodySmall) }
                }
            }
            Text(stringResource(R.string.plan_unscheduled_hint), style = MaterialTheme.typography.bodySmall)
        }
    }
}

@Preview(showSystemUi = true)
@Composable
private fun StudyPlanScreenPreview() {
    val today = LocalDate.now()
    val tasks = sampleTasks(today)
    val plan = StudyPlan(
        id = "p1",
        status = StudyPlanStatus.PROPOSED,
        sessions = listOf(
            StudySession("s1", "1", tasks[0].title, today.atTime(15, 0), today.atTime(16, 30), "Due first; high priority."),
            StudySession("s2", "2", tasks[1].title, today.plusDays(1).atTime(10, 0), today.plusDays(1).atTime(11, 0)),
        ),
        unscheduled = listOf(UnscheduledTask("3", tasks[2].title, "Needs about 2 h more than the free time before its deadline.")),
        summary = "Front-loads the work that's due first.",
        startDate = today,
        endDate = today.plusDays(6),
    )
    SmartStudentTheme {
        StudyPlanScreen(
            state = StudyPlanUiState(current = UiState.Empty, proposal = UiState.Success(buildPlanView(plan, tasks))),
            actions = StudyPlanActions(),
        )
    }
}
