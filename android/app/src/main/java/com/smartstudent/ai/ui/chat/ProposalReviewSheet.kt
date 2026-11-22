package com.smartstudent.ai.ui.chat

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Checkbox
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.SheetValue
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.smartstudent.ai.R
import com.smartstudent.ai.domain.model.TaskDraft
import com.smartstudent.ai.domain.model.withDueDate
import com.smartstudent.ai.ui.common.asString
import com.smartstudent.ai.ui.common.formatDueDate
import com.smartstudent.ai.ui.common.label
import com.smartstudent.ai.ui.tasks.edit.TaskEditActions
import com.smartstudent.ai.ui.tasks.edit.TaskForm

/** Callbacks for [ProposalReviewSheet]. */
data class ProposalReviewActions(
    val onClose: () -> Unit = {},
    val onToggle: (index: Int, accepted: Boolean) -> Unit = { _, _ -> },
    val onEdit: (index: Int?) -> Unit = {},
    val onDraftChange: (index: Int, change: (TaskDraft) -> TaskDraft) -> Unit = { _, _ -> },
    val onConfirm: () -> Unit = {},
)

/**
 * Lets the student check, edit, untick and finally confirm the tasks an assistant reply proposed.
 * Nothing is saved before "Add".
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ProposalReviewSheet(review: ProposalReview, actions: ProposalReviewActions) {
    // The sheet can't be swiped away while confirming, so the request isn't cut off halfway.
    val locked by rememberUpdatedState(review.isConfirming)
    // Hidden and Expanded only: the sheet always opens fully, with no half-open state.
    val sheetState = rememberBottomSheetState(
        SheetValue.Hidden,
        setOf(SheetValue.Hidden, SheetValue.Expanded),
        confirmValueChange = { it != SheetValue.Hidden || !locked },
    )
    ModalBottomSheet(onDismissRequest = actions.onClose, sheetState = sheetState) {
        val editing = review.editing
        if (editing != null && editing in review.items.indices) {
            ProposalEditor(review.items[editing], onDraftChange = { actions.onDraftChange(editing, it) }, onDone = { actions.onEdit(null) })
        } else {
            ProposalList(review, actions)
        }
    }
}

@Composable
private fun ProposalList(review: ProposalReview, actions: ProposalReviewActions) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .verticalScroll(rememberScrollState())
            .padding(start = 16.dp, end = 16.dp, bottom = 16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Text(stringResource(R.string.proposals_title), style = MaterialTheme.typography.titleLarge)
        Text(
            stringResource(R.string.proposals_hint),
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        review.items.forEachIndexed { index, item ->
            ProposalRow(
                item = item,
                enabled = !review.isLocked,
                onToggle = { actions.onToggle(index, it) },
                onEdit = { actions.onEdit(index) },
            )
        }
        review.error?.let { error ->
            Surface(
                color = MaterialTheme.colorScheme.errorContainer,
                contentColor = MaterialTheme.colorScheme.onErrorContainer,
                shape = RoundedCornerShape(12.dp),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Text(error.asString(), style = MaterialTheme.typography.bodyMedium, modifier = Modifier.padding(12.dp))
            }
        }
        if (review.isConfirming) LinearProgressIndicator(Modifier.fillMaxWidth())
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp, Alignment.End)) {
            TextButton(onClick = actions.onClose, enabled = !review.isConfirming) {
                Text(stringResource(if (review.expired) R.string.action_close else R.string.action_cancel))
            }
            Button(onClick = actions.onConfirm, enabled = review.canConfirm) {
                Text(pluralStringResource(R.plurals.proposals_confirm, review.acceptedCount, review.acceptedCount))
            }
        }
    }
}

@Composable
private fun ProposalRow(item: ProposalItem, enabled: Boolean, onToggle: (Boolean) -> Unit, onEdit: () -> Unit) {
    val colors = MaterialTheme.colorScheme
    val draft = item.draft
    val title = draft.title.trim().ifEmpty { stringResource(R.string.proposals_untitled) }
    Surface(color = colors.surfaceContainerHigh, shape = RoundedCornerShape(12.dp), modifier = Modifier.fillMaxWidth()) {
        Row(
            modifier = Modifier
                .toggleable(value = item.accepted, enabled = enabled, role = Role.Checkbox, onValueChange = onToggle)
                .padding(vertical = 8.dp),
            verticalAlignment = Alignment.Top,
        ) {
            // The whole row toggles; the checkbox only shows the state.
            Checkbox(checked = item.accepted, onCheckedChange = null, enabled = enabled, modifier = Modifier.padding(12.dp))
            Column(Modifier.weight(1f).padding(top = 10.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text(
                    text = title,
                    style = MaterialTheme.typography.titleMedium,
                    color = if (item.accepted) colors.onSurface else colors.onSurfaceVariant,
                )
                val due = draft.dueAt?.let { stringResource(R.string.task_due, formatDueDate(it, draft.dueDateOnly)) }
                Text(
                    text = listOfNotNull(draft.course.trim().ifEmpty { null }, due, draft.priority.label()).joinToString(" · "),
                    style = MaterialTheme.typography.bodyMedium,
                    color = colors.onSurfaceVariant,
                )
                if (due == null) {
                    Text(stringResource(R.string.proposals_no_deadline), style = MaterialTheme.typography.bodySmall, color = colors.tertiary)
                }
                item.proposal.evidence?.takeIf { it.isNotBlank() }?.let { evidence ->
                    Text(
                        text = stringResource(R.string.proposals_evidence, evidence),
                        style = MaterialTheme.typography.bodySmall,
                        fontStyle = FontStyle.Italic,
                        color = colors.onSurfaceVariant,
                        maxLines = 2,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
                if (item.needsFix) {
                    Text(stringResource(R.string.proposals_needs_fix), style = MaterialTheme.typography.bodySmall, color = colors.error)
                }
            }
            IconButton(onClick = onEdit, enabled = enabled) {
                Icon(painterResource(R.drawable.ic_edit), contentDescription = stringResource(R.string.proposals_edit, title))
            }
        }
    }
}

@Composable
private fun ProposalEditor(item: ProposalItem, onDraftChange: ((TaskDraft) -> TaskDraft) -> Unit, onDone: () -> Unit) {
    Column(Modifier.fillMaxWidth()) {
        Row(Modifier.fillMaxWidth().padding(start = 16.dp, end = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(stringResource(R.string.proposals_edit_title), style = MaterialTheme.typography.titleLarge, modifier = Modifier.weight(1f))
            TextButton(onClick = onDone) { Text(stringResource(R.string.action_done)) }
        }
        TaskForm(
            draft = item.draft,
            errors = item.errors,
            enabled = true,
            actions = TaskEditActions(
                onTitleChange = { value -> onDraftChange { it.copy(title = value) } },
                onCourseChange = { value -> onDraftChange { it.copy(course = value) } },
                onDescriptionChange = { value -> onDraftChange { it.copy(description = value) } },
                onPriorityChange = { value -> onDraftChange { it.copy(priority = value) } },
                onDueDateChange = { value -> onDraftChange { it.withDueDate(value) } },
                onDueTimeChange = { value -> onDraftChange { it.copy(dueTime = value) } },
            ),
        )
    }
}
