package com.smartstudent.ai.ui.plan.create

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.selection.toggleable
import androidx.compose.material3.Button
import androidx.compose.material3.Checkbox
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Switch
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
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.LifecycleResumeEffect
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import com.smartstudent.ai.R
import com.smartstudent.ai.data.repository.sampleTasks
import com.smartstudent.ai.domain.model.AvailabilitySlot
import com.smartstudent.ai.domain.model.DEFAULT_STUDY_DAY_END
import com.smartstudent.ai.domain.model.DEFAULT_STUDY_DAY_START
import com.smartstudent.ai.domain.model.StudyPlanLimits
import com.smartstudent.ai.domain.model.Task
import com.smartstudent.ai.ui.common.AppDatePickerDialog
import com.smartstudent.ai.ui.common.UiState
import com.smartstudent.ai.ui.common.asString
import com.smartstudent.ai.ui.common.dueLabel
import com.smartstudent.ai.ui.theme.SmartStudentTheme
import java.time.LocalDate
import java.time.format.DateTimeFormatter

@Composable
fun StudyPlanCreateRoute(
    onStarted: (jobId: String) -> Unit,
    onClose: () -> Unit,
    onEditAvailability: () -> Unit,
    viewModel: StudyPlanCreateViewModel = viewModel(factory = StudyPlanCreateViewModel.Factory),
) {
    val state by viewModel.uiState.collectAsStateWithLifecycle()
    LaunchedEffect(state.startedJobId) {
        state.startedJobId?.let(onStarted)
    }
    // Loads again when coming back from the free-times screen.
    LifecycleResumeEffect(viewModel) {
        viewModel.loadAvailability()
        onPauseOrDispose {}
    }
    StudyPlanCreateScreen(
        state = state,
        actions = StudyPlanCreateActions(
            onStartDateChange = viewModel::onStartDateChange,
            onEndDateChange = viewModel::onEndDateChange,
            onDailyMinutesChange = viewModel::onDailyMinutesChange,
            onAllTasksChange = viewModel::onAllTasksChange,
            onTaskToggle = viewModel::onTaskToggle,
            onStart = viewModel::start,
            onRetryTasks = viewModel::retryTasks,
            onRetryAvailability = viewModel::loadAvailability,
            onEditAvailability = onEditAvailability,
            onStartErrorShown = viewModel::dismissStartError,
        ),
        onClose = onClose,
    )
}

/** Callbacks for [StudyPlanCreateScreen]. */
data class StudyPlanCreateActions(
    val onStartDateChange: (LocalDate) -> Unit = {},
    val onEndDateChange: (LocalDate) -> Unit = {},
    val onDailyMinutesChange: (Int?) -> Unit = {},
    val onAllTasksChange: (Boolean) -> Unit = {},
    val onTaskToggle: (String) -> Unit = {},
    val onStart: () -> Unit = {},
    val onRetryTasks: () -> Unit = {},
    val onRetryAvailability: () -> Unit = {},
    val onEditAvailability: () -> Unit = {},
    val onStartErrorShown: () -> Unit = {},
)

private val formDateFormatter: DateTimeFormatter = DateTimeFormatter.ofPattern("EEE, MMM d")
private val timeFormatter: DateTimeFormatter = DateTimeFormatter.ofPattern("HH:mm")

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun StudyPlanCreateScreen(
    state: StudyPlanCreateUiState,
    actions: StudyPlanCreateActions,
    onClose: () -> Unit,
    modifier: Modifier = Modifier,
) {
    // While starting, Back is swallowed so the request isn't cancelled halfway; the screen closes once it started.
    BackHandler(enabled = !state.canStart) {}

    val snackbarHostState = remember { SnackbarHostState() }
    val startError = state.startError?.asString()
    LaunchedEffect(startError) {
        if (startError != null) {
            snackbarHostState.showSnackbar(startError)
            actions.onStartErrorShown()
        }
    }

    Scaffold(
        modifier = modifier,
        topBar = {
            Column {
                TopAppBar(
                    title = { Text(stringResource(R.string.plan_create_title)) },
                    navigationIcon = {
                        IconButton(onClick = onClose, enabled = state.canStart) {
                            Icon(painterResource(R.drawable.ic_close), contentDescription = stringResource(R.string.action_close))
                        }
                    },
                )
                if (state.isStarting) LinearProgressIndicator(Modifier.fillMaxWidth())
            }
        },
        snackbarHost = { SnackbarHost(snackbarHostState) },
        bottomBar = {
            Button(
                onClick = actions.onStart,
                enabled = state.canStart,
                modifier = Modifier.fillMaxWidth().padding(16.dp),
            ) { Text(stringResource(R.string.plan_create_start)) }
        },
    ) { padding ->
        LazyColumn(
            modifier = Modifier.padding(padding).fillMaxSize(),
            contentPadding = PaddingValues(16.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            item(key = "period") { PeriodSection(state, actions) }
            item(key = "minutes") { DailyMinutesSection(state.form.dailyMinutes, state.canStart, actions.onDailyMinutesChange) }
            item(key = "availability") { AvailabilitySection(state.availability, actions) }
            item(key = "tasks-header") { TasksHeader(state, actions.onAllTasksChange) }
            if (!state.form.allTasks) taskChoices(state, actions)
        }
    }
}

@Composable
private fun SectionLabel(text: String) {
    Text(text, style = MaterialTheme.typography.titleSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
}

@Composable
private fun PeriodSection(state: StudyPlanCreateUiState, actions: StudyPlanCreateActions) {
    var pickStart by rememberSaveable { mutableStateOf(false) }
    var pickEnd by rememberSaveable { mutableStateOf(false) }
    val form = state.form
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        SectionLabel(stringResource(R.string.plan_create_period))
        // FlowRow: with large fonts the "To" button moves to its own line instead of being squeezed.
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedButton(onClick = { pickStart = true }, enabled = state.canStart) {
                Text(stringResource(R.string.plan_create_from, form.startDate.format(formDateFormatter)))
            }
            OutlinedButton(onClick = { pickEnd = true }, enabled = state.canStart) {
                Text(stringResource(R.string.plan_create_to, form.endDate.format(formDateFormatter)))
            }
        }
        val error = when (state.errors.period) {
            PlanPeriodError.START_IN_PAST -> stringResource(R.string.plan_error_start_in_past)
            PlanPeriodError.END_BEFORE_START -> stringResource(R.string.plan_error_end_before_start)
            PlanPeriodError.TOO_LONG -> pluralStringResource(R.plurals.plan_error_too_long, StudyPlanLimits.MAX_DAYS, StudyPlanLimits.MAX_DAYS)
            null -> null
        }
        if (error != null) Text(error, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
    }
    if (pickStart) {
        AppDatePickerDialog(
            initial = form.startDate,
            minDate = state.today,
            onDismiss = { pickStart = false },
            onPick = { pickStart = false; actions.onStartDateChange(it) },
        )
    }
    if (pickEnd) {
        AppDatePickerDialog(
            initial = form.endDate,
            minDate = form.startDate,
            onDismiss = { pickEnd = false },
            onPick = { pickEnd = false; actions.onEndDateChange(it) },
        )
    }
}

@Composable
private fun DailyMinutesSection(selected: Int?, enabled: Boolean, onSelect: (Int?) -> Unit) {
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        SectionLabel(stringResource(R.string.plan_create_daily))
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            DAILY_MINUTES_CHOICES.forEach { minutes ->
                FilterChip(
                    selected = minutes == selected,
                    onClick = { onSelect(minutes) },
                    enabled = enabled,
                    label = {
                        Text(
                            when {
                                minutes == null -> stringResource(R.string.plan_create_daily_no_limit)
                                minutes % 60 == 0 -> pluralStringResource(R.plurals.plan_hours, minutes / 60, minutes / 60)
                                else -> pluralStringResource(R.plurals.plan_minutes, minutes, minutes)
                            },
                        )
                    },
                )
            }
        }
    }
}

@Composable
private fun AvailabilitySection(availability: UiState<List<AvailabilitySlot>>, actions: StudyPlanCreateActions) {
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        SectionLabel(stringResource(R.string.plan_free_times))
        val (text, retry) = when (availability) {
            UiState.Loading -> stringResource(R.string.state_loading) to false
            UiState.Empty -> stringResource(
                R.string.plan_create_free_times_none,
                DEFAULT_STUDY_DAY_START.format(timeFormatter),
                DEFAULT_STUDY_DAY_END.format(timeFormatter),
            ) to false
            is UiState.Success -> {
                val days = availability.data.map { it.day }.distinct().size
                pluralStringResource(R.plurals.plan_create_free_times_set, days, days) to false
            }
            is UiState.Error -> availability.message.asString() to true
        }
        Text(
            text,
            style = MaterialTheme.typography.bodyMedium,
            color = if (retry) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurfaceVariant,
        )
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            if (retry) TextButton(onClick = actions.onRetryAvailability) { Text(stringResource(R.string.action_retry)) }
            TextButton(onClick = actions.onEditAvailability) { Text(stringResource(R.string.plan_create_edit_free_times)) }
        }
    }
}

@Composable
private fun TasksHeader(state: StudyPlanCreateUiState, onAllTasksChange: (Boolean) -> Unit) {
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        SectionLabel(stringResource(R.string.plan_create_tasks))
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .toggleable(
                    value = state.form.allTasks,
                    enabled = state.canStart,
                    role = Role.Switch,
                    onValueChange = onAllTasksChange,
                ),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(stringResource(R.string.plan_create_all_tasks), Modifier.weight(1f), style = MaterialTheme.typography.bodyLarge)
            // The row handles the toggle, so the switch itself isn't a separate TalkBack stop.
            Switch(checked = state.form.allTasks, onCheckedChange = null, enabled = state.canStart)
        }
        val error = when (state.errors.tasks) {
            PlanTasksError.NONE_SELECTED -> stringResource(R.string.plan_error_no_tasks)
            PlanTasksError.TOO_MANY -> pluralStringResource(R.plurals.plan_error_too_many_tasks, StudyPlanLimits.MAX_TASKS, StudyPlanLimits.MAX_TASKS)
            null -> null
        }
        if (error != null) Text(error, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
    }
}

private fun LazyListScope.taskChoices(state: StudyPlanCreateUiState, actions: StudyPlanCreateActions) {
    when (val tasks = state.tasks) {
        UiState.Loading -> item(key = "tasks-loading") { Text(stringResource(R.string.state_loading)) }
        UiState.Empty -> item(key = "tasks-empty") {
            Text(stringResource(R.string.plan_create_no_open_tasks), color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        is UiState.Error -> item(key = "tasks-error") {
            Column {
                Text(tasks.message.asString(), color = MaterialTheme.colorScheme.error)
                TextButton(onClick = actions.onRetryTasks) { Text(stringResource(R.string.action_retry)) }
            }
        }
        is UiState.Success -> items(tasks.data, key = { "task-${it.id}" }) { task ->
            TaskChoice(task, task.id in state.form.selectedTaskIds, state.canStart) { actions.onTaskToggle(task.id) }
        }
    }
}

@Composable
private fun TaskChoice(task: Task, checked: Boolean, enabled: Boolean, onToggle: () -> Unit) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .toggleable(value = checked, enabled = enabled, role = Role.Checkbox, onValueChange = { onToggle() }),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Checkbox(checked = checked, onCheckedChange = null, enabled = enabled)
        Column(Modifier.weight(1f)) {
            Text(task.title, style = MaterialTheme.typography.bodyLarge)
            Text(
                task.dueLabel(),
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }
}

@Preview(showSystemUi = true)
@Composable
private fun StudyPlanCreateScreenPreview() {
    val today = LocalDate.now()
    SmartStudentTheme {
        StudyPlanCreateScreen(
            state = StudyPlanCreateUiState(
                today = today,
                form = StudyPlanForm.default(today).copy(allTasks = false, selectedTaskIds = setOf("1")),
                tasks = UiState.Success(sampleTasks(today).take(3)),
                availability = UiState.Empty,
            ),
            actions = StudyPlanCreateActions(),
            onClose = {},
        )
    }
}
