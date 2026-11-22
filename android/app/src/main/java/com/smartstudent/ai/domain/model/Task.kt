package com.smartstudent.ai.domain.model

import java.time.LocalDate
import java.time.LocalDateTime
import java.time.LocalTime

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

/** Time stored for a date-only deadline (contract v0.3: 23:59 local). */
val DATE_ONLY_DUE_TIME: LocalTime = LocalTime.of(23, 59)

/**
 * The fields a student can enter when creating or editing a task. Status is changed separately,
 * from the detail screen. Blank [description]/[course] mean "not set".
 *
 * Repositories receive the complete new values, not a diff, so they decide how to encode cleared
 * fields on the wire (PATCH `null` clearing is still an open question for the backend).
 */
data class TaskDraft(
    val title: String,
    val course: String = "",
    val description: String = "",
    val dueDate: LocalDate? = null,
    /** Null means date only. Ignored when [dueDate] is null. */
    val dueTime: LocalTime? = null,
    val priority: TaskPriority = TaskPriority.MEDIUM,
) {
    val dueAt: LocalDateTime? get() = dueDate?.atTime(dueTime ?: DATE_ONLY_DUE_TIME)
    val dueDateOnly: Boolean get() = dueDate != null && dueTime == null
}

/** Sets the deadline date; null removes the deadline together with its time. */
fun TaskDraft.withDueDate(date: LocalDate?): TaskDraft = copy(dueDate = date, dueTime = if (date == null) null else dueTime)

fun Task.toDraft(): TaskDraft = TaskDraft(
    title = title,
    course = course,
    description = description,
    dueDate = dueAt?.toLocalDate(),
    dueTime = if (dueAt == null || dueDateOnly) null else dueAt.toLocalTime(),
    priority = priority,
)
