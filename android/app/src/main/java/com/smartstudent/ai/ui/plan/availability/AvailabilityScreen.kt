package com.smartstudent.ai.ui.plan.availability

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.InputChip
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
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalLocale
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import com.smartstudent.ai.R
import com.smartstudent.ai.domain.model.AvailabilityLimits
import com.smartstudent.ai.domain.model.AvailabilitySlot
import com.smartstudent.ai.domain.model.DEFAULT_STUDY_DAY_END
import com.smartstudent.ai.domain.model.DEFAULT_STUDY_DAY_START
import com.smartstudent.ai.ui.common.AppTimePickerDialog
import com.smartstudent.ai.ui.common.UiState
import com.smartstudent.ai.ui.common.UiStateContent
import com.smartstudent.ai.ui.common.asString
import com.smartstudent.ai.ui.theme.SmartStudentTheme
import java.time.DayOfWeek
import java.time.LocalTime
import java.time.format.DateTimeFormatter
import java.time.format.TextStyle

@Composable
fun AvailabilityRoute(
    onDone: () -> Unit,
    viewModel: AvailabilityViewModel = viewModel(factory = AvailabilityViewModel.Factory),
) {
    val state by viewModel.uiState.collectAsStateWithLifecycle()
    LaunchedEffect(state.saved) {
        if (state.saved) onDone()
    }
    AvailabilityScreen(
        state = state,
        actions = AvailabilityActions(
            onAddSlot = { viewModel.addSlot(it) },
            onRemoveSlot = viewModel::removeSlot,
            onSave = viewModel::save,
            onRetryLoad = viewModel::retryLoad,
            onSaveErrorShown = viewModel::dismissSaveError,
        ),
        onClose = onDone,
    )
}

/** Callbacks for [AvailabilityScreen]. */
data class AvailabilityActions(
    val onAddSlot: (AvailabilitySlot) -> Unit = {},
    val onRemoveSlot: (AvailabilitySlot) -> Unit = {},
    val onSave: () -> Unit = {},
    val onRetryLoad: () -> Unit = {},
    val onSaveErrorShown: () -> Unit = {},
)

private val slotTimeFormatter: DateTimeFormatter = DateTimeFormatter.ofPattern("HH:mm")

@Composable
private fun AvailabilitySlot.label(): String =
    stringResource(R.string.availability_slot, start.format(slotTimeFormatter), end.format(slotTimeFormatter))

@Composable
private fun DayOfWeek.label(): String = getDisplayName(TextStyle.FULL, LocalLocale.current.platformLocale)

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun AvailabilityScreen(
    state: AvailabilityUiState,
    actions: AvailabilityActions,
    onClose: () -> Unit,
    modifier: Modifier = Modifier,
) {
    var confirmDiscard by rememberSaveable { mutableStateOf(false) }
    // The day whose "Add time" dialog is open, by name so it survives rotation.
    var addingTo by rememberSaveable { mutableStateOf<String?>(null) }
    val requestClose = { if (state.hasUnsavedChanges) confirmDiscard = true else onClose() }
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
                    title = { Text(stringResource(R.string.plan_free_times)) },
                    navigationIcon = {
                        IconButton(onClick = requestClose, enabled = !state.isSaving) {
                            Icon(painterResource(R.drawable.ic_close), contentDescription = stringResource(R.string.action_close))
                        }
                    },
                    actions = {
                        TextButton(onClick = actions.onSave, enabled = state.canSave) { Text(stringResource(R.string.action_save)) }
                    },
                )
                if (state.isSaving) LinearProgressIndicator(Modifier.fillMaxWidth())
            }
        },
        snackbarHost = { SnackbarHost(snackbarHostState) },
    ) { padding ->
        UiStateContent(
            state = state.load,
            emptyMessage = "",
            onRetry = actions.onRetryLoad,
            modifier = Modifier.padding(padding),
        ) {
            LazyColumn(
                modifier = Modifier.fillMaxSize(),
                contentPadding = PaddingValues(16.dp),
                verticalArrangement = Arrangement.spacedBy(16.dp),
            ) {
                item(key = "hint") {
                    Text(
                        if (state.slots.isEmpty()) {
                            stringResource(
                                R.string.availability_hint_none,
                                DEFAULT_STUDY_DAY_START.format(slotTimeFormatter),
                                DEFAULT_STUDY_DAY_END.format(slotTimeFormatter),
                            )
                        } else {
                            stringResource(R.string.availability_hint)
                        },
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                items(DayOfWeek.entries, key = { it.name }) { day ->
                    DaySlots(
                        day = day,
                        slots = state.slotsOn(day),
                        enabled = state.canEdit,
                        onAdd = { addingTo = day.name },
                        onRemove = actions.onRemoveSlot,
                    )
                }
            }
        }
    }

    val addDay = addingTo?.let(DayOfWeek::valueOf)
    if (addDay != null && state.canEdit) {
        AddSlotDialog(
            day = addDay,
            existing = state.slots,
            onDismiss = { addingTo = null },
            onAdd = { addingTo = null; actions.onAddSlot(it) },
        )
    }

    if (confirmDiscard) {
        AlertDialog(
            onDismissRequest = { confirmDiscard = false },
            title = { Text(stringResource(R.string.availability_discard_title)) },
            text = { Text(stringResource(R.string.availability_discard_message)) },
            confirmButton = {
                TextButton(onClick = { confirmDiscard = false; onClose() }) { Text(stringResource(R.string.action_discard)) }
            },
            dismissButton = {
                TextButton(onClick = { confirmDiscard = false }) { Text(stringResource(R.string.action_keep_editing)) }
            },
        )
    }
}

@Composable
private fun DaySlots(
    day: DayOfWeek,
    slots: List<AvailabilitySlot>,
    enabled: Boolean,
    onAdd: () -> Unit,
    onRemove: (AvailabilitySlot) -> Unit,
) {
    val dayName = day.label()
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(dayName, style = MaterialTheme.typography.titleSmall, modifier = Modifier.weight(1f).semantics { heading() })
            val addLabel = stringResource(R.string.availability_add_for, dayName)
            TextButton(
                onClick = onAdd,
                enabled = enabled && slots.size < AvailabilityLimits.MAX_SLOTS_PER_DAY,
                modifier = Modifier.semantics { contentDescription = addLabel },
            ) {
                Icon(painterResource(R.drawable.ic_add), contentDescription = null, Modifier.size(18.dp))
                Text(stringResource(R.string.availability_add))
            }
        }
        if (slots.isEmpty()) {
            Text(
                stringResource(R.string.availability_day_none),
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        } else {
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                slots.forEach { slot ->
                    val label = slot.label()
                    val removeLabel = stringResource(R.string.availability_remove, dayName, label)
                    InputChip(
                        selected = false,
                        onClick = { onRemove(slot) },
                        enabled = enabled,
                        label = { Text(label) },
                        trailingIcon = { Icon(painterResource(R.drawable.ic_close), contentDescription = null, Modifier.size(18.dp)) },
                        modifier = Modifier.semantics { contentDescription = removeLabel },
                    )
                }
            }
        }
    }
}

/** A suggested new slot for [day]: two hours after the day's last slot, or 09:00–11:00. */
private fun suggestedSlot(day: DayOfWeek, existing: List<AvailabilitySlot>): AvailabilitySlot {
    val start = existing.filter { it.day == day }.maxOfOrNull { it.end } ?: DEFAULT_STUDY_DAY_START
    val end = if (start >= LocalTime.of(21, 59)) LocalTime.of(23, 59) else start.plusHours(2)
    return AvailabilitySlot(day, start, end)
}

@Composable
private fun AddSlotDialog(
    day: DayOfWeek,
    existing: List<AvailabilitySlot>,
    onDismiss: () -> Unit,
    onAdd: (AvailabilitySlot) -> Unit,
) {
    val suggestion = remember(day) { suggestedSlot(day, existing) }
    var start by rememberSaveable { mutableStateOf(suggestion.start.toString()) }
    var end by rememberSaveable { mutableStateOf(suggestion.end.toString()) }
    var picking by rememberSaveable { mutableStateOf<String?>(null) }
    val slot = AvailabilitySlot(day, LocalTime.parse(start), LocalTime.parse(end))
    val error = slotError(slot, existing)

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(stringResource(R.string.availability_add_title, day.label())) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                    OutlinedButton(onClick = { picking = PICK_START }) {
                        Text(stringResource(R.string.availability_from, slot.start.format(slotTimeFormatter)))
                    }
                    OutlinedButton(onClick = { picking = PICK_END }) {
                        Text(stringResource(R.string.availability_to, slot.end.format(slotTimeFormatter)))
                    }
                }
                val message = when (error) {
                    SlotError.END_NOT_AFTER_START -> stringResource(R.string.availability_error_end)
                    SlotError.TOO_SHORT -> pluralStringResource(
                        R.plurals.availability_error_too_short,
                        AvailabilityLimits.MIN_SLOT_MINUTES,
                        AvailabilityLimits.MIN_SLOT_MINUTES,
                    )
                    SlotError.OVERLAPS -> stringResource(R.string.availability_error_overlaps)
                    SlotError.TOO_MANY -> pluralStringResource(
                        R.plurals.availability_error_too_many,
                        AvailabilityLimits.MAX_SLOTS_PER_DAY,
                        AvailabilityLimits.MAX_SLOTS_PER_DAY,
                    )
                    null -> null
                }
                if (message != null) {
                    Text(message, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall, textAlign = TextAlign.Start)
                }
            }
        },
        confirmButton = {
            TextButton(onClick = { onAdd(slot) }, enabled = error == null) { Text(stringResource(R.string.availability_add)) }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text(stringResource(R.string.action_cancel)) } },
    )

    when (picking) {
        PICK_START -> AppTimePickerDialog(
            initial = slot.start,
            title = stringResource(R.string.availability_pick_start),
            onDismiss = { picking = null },
            onPick = { picking = null; start = it.toString() },
        )
        PICK_END -> AppTimePickerDialog(
            initial = slot.end,
            title = stringResource(R.string.availability_pick_end),
            onDismiss = { picking = null },
            onPick = { picking = null; end = it.toString() },
        )
    }
}

private const val PICK_START = "start"
private const val PICK_END = "end"

@Preview(showSystemUi = true)
@Composable
private fun AvailabilityScreenPreview() {
    val slots = listOf(
        AvailabilitySlot(DayOfWeek.MONDAY, LocalTime.of(9, 0), LocalTime.of(12, 0)),
        AvailabilitySlot(DayOfWeek.MONDAY, LocalTime.of(14, 0), LocalTime.of(17, 0)),
        AvailabilitySlot(DayOfWeek.WEDNESDAY, LocalTime.of(18, 0), LocalTime.of(20, 0)),
    )
    SmartStudentTheme {
        AvailabilityScreen(
            state = AvailabilityUiState(load = UiState.Success(Unit), slots = slots),
            actions = AvailabilityActions(),
            onClose = {},
        )
    }
}
