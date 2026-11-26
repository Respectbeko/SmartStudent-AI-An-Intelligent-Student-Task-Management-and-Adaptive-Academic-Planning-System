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
    /** Contract v0.4. Null when unknown (e.g. a backend that doesn't send it yet). */
    val category: TaskCategory? = null,
    /** Contract v0.5: how long the student expects it to take. Null when not estimated. */
    val estimatedMinutes: Int? = null,
)

enum class TaskPriority { LOW, MEDIUM, HIGH }

enum class TaskStatus { TODO, IN_PROGRESS, DONE }

/** The kind of academic task (contract v0.4), as the AI classifies it. */
enum class TaskCategory { ASSIGNMENT, EXAM, PROJECT, QUIZ, PRESENTATION, OTHER }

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
    /**
     * Contract v0.4. Not editable in the app yet: it's carried from the task or proposal so it survives
     * a save. Null means "don't send", and the backend keeps its value (or uses `other` on create).
     */
    val category: TaskCategory? = null,
    /**
     * Contract v0.5: minutes the student expects the task to take (15–1440). Null means not estimated,
     * and the study planner then guesses from the priority. Unlike [category], null is sent: it clears the value.
     */
    val estimatedMinutes: Int? = null,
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
    category = category,
    estimatedMinutes = estimatedMinutes,
)
