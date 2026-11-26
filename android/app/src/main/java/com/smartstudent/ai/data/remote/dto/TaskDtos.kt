package com.smartstudent.ai.data.remote.dto

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

// Wire format agreed with the backend: see docs/api-contract.md (repo root).
// All timestamps are ISO-8601 strings with a UTC offset, e.g. "2026-11-20T23:59:00Z".
//
// Deadlines: `due_at` is null when a task has no deadline. When the student gave only a date,
// `due_date_only` is true, `due_date` is that date ("YYYY-MM-DD", v0.4) and `due_at` is 23:59 of that day
// in the student's time zone. The app reads and sends `due_date` for date-only deadlines, so the day never
// shifts between time zones.

@Serializable
enum class TaskPriorityDto {
    @SerialName("low") LOW,
    @SerialName("medium") MEDIUM,
    @SerialName("high") HIGH,
}

@Serializable
enum class TaskStatusDto {
    @SerialName("todo") TODO,
    @SerialName("in_progress") IN_PROGRESS,
    @SerialName("done") DONE,
    ;

    /** The JSON/query-string value, e.g. "in_progress". */
    val wireValue: String get() = serializer().descriptor.getElementName(ordinal)
}

/** v0.4: the kind of academic task, as Person Z's extraction classifies it. */
@Serializable
enum class TaskCategoryDto {
    @SerialName("assignment") ASSIGNMENT,
    @SerialName("exam") EXAM,
    @SerialName("project") PROJECT,
    @SerialName("quiz") QUIZ,
    @SerialName("presentation") PRESENTATION,
    @SerialName("other") OTHER,
}

@Serializable
data class TaskDto(
    val id: String,
    val title: String,
    val description: String? = null,
    val course: String? = null,
    /** v0.3: null when the task has no deadline. */
    @SerialName("due_at") val dueAt: String? = null,
    /** v0.3: true when only the date matters (see the file comment). */
    @SerialName("due_date_only") val dueDateOnly: Boolean = false,
    /** v0.4: the date of a date-only deadline, "YYYY-MM-DD". Wins over [dueAt] when [dueDateOnly] is true. */
    @SerialName("due_date") val dueDate: String? = null,
    val priority: TaskPriorityDto = TaskPriorityDto.MEDIUM,
    val status: TaskStatusDto = TaskStatusDto.TODO,
    /** v0.4. Null when missing or unknown to this app version. */
    val category: TaskCategoryDto? = null,
    /** v0.5: 15–1440, null when not estimated. */
    @SerialName("estimated_minutes") val estimatedMinutes: Int? = null,
    @SerialName("created_at") val createdAt: String,
    @SerialName("updated_at") val updatedAt: String,
)

/** Body of `POST /tasks`. Only [title] is required (v0.3: the deadline is optional). */
@Serializable
data class TaskCreateRequest(
    val title: String,
    val description: String? = null,
    val course: String? = null,
    @SerialName("due_at") val dueAt: String? = null,
    @SerialName("due_date_only") val dueDateOnly: Boolean = false,
    /** v0.4: set exactly when [dueDateOnly] is true. */
    @SerialName("due_date") val dueDate: String? = null,
    val priority: TaskPriorityDto = TaskPriorityDto.MEDIUM,
    /** v0.4: omitted when unknown; the backend then uses `other`. */
    val category: TaskCategoryDto? = null,
    /** v0.5: omitted when not estimated. Not part of a confirmed proposal (the confirm endpoint doesn't take it). */
    @SerialName("estimated_minutes") val estimatedMinutes: Int? = null,
)

/**
 * Fields of a `PATCH /tasks/{id}` body: only non-null fields are sent and changed. To clear a field with
 * an explicit `null`, wrap it with `patchBody(request, cleared)` (TaskMappers.kt).
 */
@Serializable
data class TaskUpdateRequest(
    val title: String? = null,
    val description: String? = null,
    val course: String? = null,
    @SerialName("due_at") val dueAt: String? = null,
    @SerialName("due_date_only") val dueDateOnly: Boolean? = null,
    @SerialName("due_date") val dueDate: String? = null,
    val priority: TaskPriorityDto? = null,
    val status: TaskStatusDto? = null,
    val category: TaskCategoryDto? = null,
    /** v0.5. To clear it, send an explicit null through `patchBody`. */
    @SerialName("estimated_minutes") val estimatedMinutes: Int? = null,
)
