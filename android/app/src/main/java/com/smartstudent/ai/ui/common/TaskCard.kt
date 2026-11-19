package com.smartstudent.ai.ui.common

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Card
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import com.smartstudent.ai.R
import com.smartstudent.ai.data.repository.sampleTasks
import com.smartstudent.ai.domain.model.Task
import com.smartstudent.ai.domain.model.TaskPriority
import com.smartstudent.ai.domain.model.TaskStatus
import com.smartstudent.ai.ui.theme.SmartStudentTheme
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter

private val dueFormatter: DateTimeFormatter = DateTimeFormatter.ofPattern("EEE, MMM d · HH:mm")
private val dueDateOnlyFormatter: DateTimeFormatter = DateTimeFormatter.ofPattern("EEE, MMM d")

fun formatDueDate(dueAt: LocalDateTime, dateOnly: Boolean = false): String =
    dueAt.format(if (dateOnly) dueDateOnlyFormatter else dueFormatter)

/** "Due Fri, Nov 20 · 23:59", "Due Fri, Nov 20", or "No deadline". */
@Composable
fun Task.dueLabel(): String = dueAt?.let { stringResource(R.string.task_due, formatDueDate(it, dueDateOnly)) }
    ?: stringResource(R.string.task_no_deadline)

@Composable
fun TaskCard(task: Task, onClick: () -> Unit, modifier: Modifier = Modifier) {
    val done = task.status == TaskStatus.DONE
    Card(onClick = onClick, modifier = modifier.fillMaxWidth()) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                // Course is optional in the API contract; keep the badge right-aligned either way.
                Text(
                    text = task.course,
                    style = MaterialTheme.typography.labelLarge,
                    color = MaterialTheme.colorScheme.primary,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.weight(1f),
                )
                PriorityBadge(task.priority)
            }
            Text(
                text = task.title,
                style = MaterialTheme.typography.titleMedium,
                textDecoration = if (done) TextDecoration.LineThrough else null,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
            )
            Text(
                text = task.dueLabel(),
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }
}

@Composable
fun PriorityBadge(priority: TaskPriority, modifier: Modifier = Modifier) {
    val colors = MaterialTheme.colorScheme
    val (container, content) = when (priority) {
        TaskPriority.HIGH -> colors.errorContainer to colors.onErrorContainer
        TaskPriority.MEDIUM -> colors.tertiaryContainer to colors.onTertiaryContainer
        TaskPriority.LOW -> colors.secondaryContainer to colors.onSecondaryContainer
    }
    Surface(color = container, contentColor = content, shape = RoundedCornerShape(50), modifier = modifier) {
        Text(
            text = priority.label(),
            style = MaterialTheme.typography.labelMedium,
            modifier = Modifier.padding(horizontal = 10.dp, vertical = 4.dp),
        )
    }
}

@Composable
fun TaskPriority.label(): String = stringResource(
    when (this) {
        TaskPriority.LOW -> R.string.priority_low
        TaskPriority.MEDIUM -> R.string.priority_medium
        TaskPriority.HIGH -> R.string.priority_high
    },
)

@Composable
fun TaskStatus.label(): String = stringResource(
    when (this) {
        TaskStatus.TODO -> R.string.status_todo
        TaskStatus.IN_PROGRESS -> R.string.status_in_progress
        TaskStatus.DONE -> R.string.status_done
    },
)

@Preview
@Composable
private fun TaskCardPreview() {
    SmartStudentTheme {
        TaskCard(task = sampleTasks(LocalDate.now()).first(), onClick = {})
    }
}
