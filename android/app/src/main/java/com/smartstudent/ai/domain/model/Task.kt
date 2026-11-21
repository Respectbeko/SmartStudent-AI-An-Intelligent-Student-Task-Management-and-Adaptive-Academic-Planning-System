package com.smartstudent.ai.domain.model

import java.time.LocalDateTime

/**
 * App-side model of an academic task. Network DTOs (agreed with the backend) are mapped
 * into this type in the data layer, so UI code never depends on the wire format.
 */
data class Task(
    val id: String,
    val title: String,
    val course: String,
    val description: String,
    /** Local due time, or null when the task has no deadline. */
    val dueAt: LocalDateTime?,
    val priority: TaskPriority,
    val status: TaskStatus,
    /** True when only the date is known; [dueAt] is then 23:59 of that day and the UI shows no time. */
    val dueDateOnly: Boolean = false,
)

enum class TaskPriority { LOW, MEDIUM, HIGH }

enum class TaskStatus { TODO, IN_PROGRESS, DONE }

/** Sorts by deadline, earliest first, with tasks without a deadline last. */
val TaskDeadlineOrder: Comparator<Task> = compareBy(nullsLast()) { it.dueAt }
