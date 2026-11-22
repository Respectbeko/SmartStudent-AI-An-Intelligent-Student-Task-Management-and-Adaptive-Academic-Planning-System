package com.smartstudent.ai.ui.tasks.edit

import android.text.format.DateFormat
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.DatePicker
import androidx.compose.material3.DatePickerDialog
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TimePicker
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.rememberDatePickerState
import androidx.compose.material3.rememberTimePickerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import com.smartstudent.ai.R
import com.smartstudent.ai.domain.model.TaskDraft
import com.smartstudent.ai.domain.model.TaskPriority
import com.smartstudent.ai.ui.common.UiState
import com.smartstudent.ai.ui.common.UiStateContent
import com.smartstudent.ai.ui.common.asString
import com.smartstudent.ai.ui.common.label
import com.smartstudent.ai.ui.theme.SmartStudentTheme
import java.time.Instant
import java.time.LocalDate
import java.time.LocalTime
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter

@Composable
fun TaskEditRoute(
    onDone: () -> Unit,
    viewModel: TaskEditViewModel = viewModel(factory = TaskEditViewModel.Factory),
) {
    val state by viewModel.uiState.collectAsStateWithLifecycle()
    LaunchedEffect(state.saved) {
        if (state.saved) onDone()
    }
    TaskEditScreen(
        state = state,
        actions = TaskEditActions(
            onTitleChange = viewModel::onTitleChange,
            onCourseChange = viewModel::onCourseChange,
            onDescriptionChange = viewModel::onDescriptionChange,
            onPriorityChange = viewModel::onPriorityChange,
            onDueDateChange = viewModel::onDueDateChange,
            onDueTimeChange = viewModel::onDueTimeChange,
            onSave = viewModel::save,
            onRetryLoad = viewModel::retryLoad,
            onSaveErrorShown = viewModel::dismissSaveError,
        ),
        onClose = onDone,
    )
}

/** Callbacks for [TaskEditScreen], grouped to keep the signature readable. */
data class TaskEditActions(
    val onTitleChange: (String) -> Unit = {},
    val onCourseChange: (String) -> Unit = {},
    val onDescriptionChange: (String) -> Unit = {},
    val onPriorityChange: (TaskPriority) -> Unit = {},
    val onDueDateChange: (LocalDate?) -> Unit = {},
    val onDueTimeChange: (LocalTime?) -> Unit = {},
    val onSave: () -> Unit = {},
    val onRetryLoad: () -> Unit = {},
    val onSaveErrorShown: () -> Unit = {},
)

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun TaskEditScreen(
    state: TaskEditUiState,
    actions: TaskEditActions,
    onClose: () -> Unit,
    modifier: Modifier = Modifier,
) {
    var confirmDiscard by rememberSaveable { mutableStateOf(false) }
    val requestClose = { if (state.hasUnsavedChanges) confirmDiscard = true else onClose() }
    // While saving, Back is swallowed: leaving would cancel the save halfway. The screen closes once
    // the task is saved, and a failed save shows its error here.
    BackHandler(enabled = state.hasUnsavedChanges || state.isSaving) {
        if (!state.isSaving) confirmDiscard = true
    }

    val snackbarHostState = remember { SnackbarHostState() }
    val saveError = state.saveError?.asString()
    LaunchedEffect(saveError) {
        if (saveError != null) {
            snackbarHostState.showSnackbar(saveError)
            actions.onSaveErrorShown()
        }
    }

    Scaffold(
        modifier = modifier,
        topBar = {
            Column {
                TopAppBar(
                    title = { Text(stringResource(if (state.isNew) R.string.task_edit_title_new else R.string.task_edit_title_edit)) },
                    navigationIcon = {
                        IconButton(onClick = requestClose, enabled = !state.isSaving) {
                            Icon(painterResource(R.drawable.ic_close), contentDescription = stringResource(R.string.action_close))
                        }
                    },
                    actions = {
                        TextButton(onClick = actions.onSave, enabled = state.canSave) {
                            Text(stringResource(R.string.action_save))
                        }
                    },
                )
                if (state.isSaving) LinearProgressIndicator(Modifier.fillMaxWidth())
            }
        },
        snackbarHost = { SnackbarHost(snackbarHostState) },
    ) { padding ->
        UiStateContent(
            state = state.form,
            emptyMessage = stringResource(R.string.task_not_found),
            onRetry = actions.onRetryLoad,
            // Consume the Scaffold insets so the form's imePadding only adds what the keyboard covers beyond them.
            modifier = Modifier.padding(padding).consumeWindowInsets(padding),
        ) {
            TaskForm(
                draft = state.draft,
                errors = state.errors,
                enabled = !state.isSaving,
                actions = actions,
                modifier = Modifier.fillMaxSize(),
            )
        }
    }

    if (confirmDiscard) {
        AlertDialog(
            onDismissRequest = { confirmDiscard = false },
            title = { Text(stringResource(R.string.task_edit_discard_title)) },
            text = { Text(stringResource(R.string.task_edit_discard_message)) },
            confirmButton = {
                TextButton(onClick = { confirmDiscard = false; onClose() }) {
                    Text(stringResource(R.string.action_discard))
                }
            },
            dismissButton = {
                TextButton(onClick = { confirmDiscard = false }) { Text(stringResource(R.string.action_keep_editing)) }
            },
        )
    }
}

/** The task fields. Also used to edit AI-proposed tasks before they're confirmed. */
@Composable
internal fun TaskForm(
    draft: TaskDraft,
    errors: TaskFormErrors,
    enabled: Boolean,
    actions: TaskEditActions,
    modifier: Modifier = Modifier,
) {
    Column(
        modifier = modifier
            // Before verticalScroll: shrinks the viewport above the keyboard, so focused fields scroll into view.
            .imePadding()
            .verticalScroll(rememberScrollState())
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp),
    ) {
        OutlinedTextField(
            value = draft.title,
            onValueChange = actions.onTitleChange,
            label = { Text(stringResource(R.string.task_field_title)) },
            singleLine = true,
            enabled = enabled,
            isError = errors.title != null,
            supportingText = {
                when (errors.title) {
                    TitleError.REQUIRED -> Text(stringResource(R.string.task_error_title_required))
                    TitleError.TOO_LONG -> Text(tooLongText(TaskFieldLimits.TITLE_MAX))
                    null -> Unit
                }
            },
            keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Sentences),
            modifier = Modifier.fillMaxWidth(),
        )
        OutlinedTextField(
            value = draft.course,
            onValueChange = actions.onCourseChange,
            label = { Text(stringResource(R.string.task_field_course)) },
            placeholder = { Text(stringResource(R.string.task_field_course_hint)) },
            singleLine = true,
            enabled = enabled,
            isError = errors.courseTooLong,
            supportingText = if (errors.courseTooLong) {
                { Text(tooLongText(TaskFieldLimits.COURSE_MAX)) }
            } else {
                null
            },
            keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Characters),
            modifier = Modifier.fillMaxWidth(),
        )
        OutlinedTextField(
            value = draft.description,
            onValueChange = actions.onDescriptionChange,
            label = { Text(stringResource(R.string.task_field_description)) },
            minLines = 3,
            enabled = enabled,
            isError = errors.descriptionTooLong,
            supportingText = if (errors.descriptionTooLong) {
                { Text(tooLongText(TaskFieldLimits.DESCRIPTION_MAX)) }
            } else {
                null
            },
            keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Sentences),
            modifier = Modifier.fillMaxWidth(),
        )

        SectionLabel(stringResource(R.string.task_detail_priority))
        PrioritySelector(draft.priority, enabled, actions.onPriorityChange)

        SectionLabel(stringResource(R.string.task_field_deadline))
        DeadlineEditor(
            date = draft.dueDate,
            time = draft.dueTime,
            enabled = enabled,
            onDateChange = actions.onDueDateChange,
            onTimeChange = actions.onDueTimeChange,
        )
    }
}

@Composable
private fun tooLongText(max: Int): String = pluralStringResource(R.plurals.task_error_too_long, max, max)

@Composable
private fun SectionLabel(text: String) {
    Text(text, style = MaterialTheme.typography.titleSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun PrioritySelector(selected: TaskPriority, enabled: Boolean, onSelect: (TaskPriority) -> Unit) {
    SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth()) {
        TaskPriority.entries.forEachIndexed { index, priority ->
            SegmentedButton(
                selected = priority == selected,
                onClick = { onSelect(priority) },
                enabled = enabled,
                shape = SegmentedButtonDefaults.itemShape(index, TaskPriority.entries.size),
                label = { Text(priority.label()) },
            )
        }
    }
}

private val formDateFormatter: DateTimeFormatter = DateTimeFormatter.ofPattern("EEE, MMM d, yyyy")
private val formTimeFormatter: DateTimeFormatter = DateTimeFormatter.ofPattern("HH:mm")

@Composable
private fun DeadlineEditor(
    date: LocalDate?,
    time: LocalTime?,
    enabled: Boolean,
    onDateChange: (LocalDate?) -> Unit,
    onTimeChange: (LocalTime?) -> Unit,
) {
    var pickDate by rememberSaveable { mutableStateOf(false) }
    var pickTime by rememberSaveable { mutableStateOf(false) }

    if (date == null) {
        OutlinedButton(onClick = { pickDate = true }, enabled = enabled) {
            Text(stringResource(R.string.task_deadline_add))
        }
    } else {
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                OutlinedButton(onClick = { pickDate = true }, enabled = enabled) { Text(date.format(formDateFormatter)) }
                OutlinedButton(onClick = { pickTime = true }, enabled = enabled) {
                    Text(time?.format(formTimeFormatter) ?: stringResource(R.string.task_deadline_add_time))
                }
            }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                if (time != null) {
                    TextButton(onClick = { onTimeChange(null) }, enabled = enabled) {
                        Text(stringResource(R.string.task_deadline_remove_time))
                    }
                }
                TextButton(onClick = { onDateChange(null) }, enabled = enabled) {
                    Text(stringResource(R.string.task_deadline_remove))
                }
            }
            Text(
                text = stringResource(if (time == null) R.string.task_deadline_date_only_hint else R.string.task_deadline_time_hint),
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }

    if (pickDate) {
        DeadlineDatePicker(initial = date, onDismiss = { pickDate = false }, onPick = { pickDate = false; onDateChange(it) })
    }
    if (pickTime) {
        DeadlineTimePicker(initial = time, onDismiss = { pickTime = false }, onPick = { pickTime = false; onTimeChange(it) })
    }
}

// The Material date picker works in UTC milliseconds at midnight; convert at the edge.
private fun LocalDate.toPickerMillis(): Long = atStartOfDay(ZoneOffset.UTC).toInstant().toEpochMilli()
private fun Long.pickerMillisToDate(): LocalDate = Instant.ofEpochMilli(this).atOffset(ZoneOffset.UTC).toLocalDate()

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun DeadlineDatePicker(initial: LocalDate?, onDismiss: () -> Unit, onPick: (LocalDate) -> Unit) {
    val pickerState = rememberDatePickerState(initialSelectedDateMillis = (initial ?: LocalDate.now()).toPickerMillis())
    DatePickerDialog(
        onDismissRequest = onDismiss,
        confirmButton = {
            TextButton(
                onClick = { pickerState.selectedDateMillis?.let { onPick(it.pickerMillisToDate()) } ?: onDismiss() },
                enabled = pickerState.selectedDateMillis != null,
            ) { Text(stringResource(R.string.action_ok)) }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text(stringResource(R.string.action_cancel)) } },
    ) {
        DatePicker(state = pickerState)
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun DeadlineTimePicker(initial: LocalTime?, onDismiss: () -> Unit, onPick: (LocalTime) -> Unit) {
    val start = initial ?: LocalTime.of(17, 0)
    val pickerState = rememberTimePickerState(
        initialHour = start.hour,
        initialMinute = start.minute,
        is24Hour = DateFormat.is24HourFormat(LocalContext.current),
    )
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(stringResource(R.string.task_deadline_pick_time)) },
        text = { TimePicker(state = pickerState) },
        confirmButton = {
            TextButton(onClick = { onPick(LocalTime.of(pickerState.hour, pickerState.minute)) }) {
                Text(stringResource(R.string.action_ok))
            }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text(stringResource(R.string.action_cancel)) } },
    )
}

@Preview(showSystemUi = true)
@Composable
private fun TaskEditScreenPreview() {
    SmartStudentTheme {
        TaskEditScreen(
            state = TaskEditUiState(
                isNew = true,
                form = UiState.Success(Unit),
                draft = TaskDraft(
                    title = "Lab report: Ohm's law",
                    course = "PHYS 102",
                    dueDate = LocalDate.now().plusDays(2),
                    priority = TaskPriority.HIGH,
                ),
            ),
            actions = TaskEditActions(),
            onClose = {},
        )
    }
}
