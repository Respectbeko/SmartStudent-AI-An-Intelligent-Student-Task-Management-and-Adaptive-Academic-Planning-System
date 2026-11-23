package com.smartstudent.ai.data.remote.dto

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

// Wire format agreed with the backend: see docs/api-contract.md (repo root).
// All timestamps are ISO-8601 strings with a UTC offset, e.g. "2026-11-20T23:59:00Z".
//
// Deadlines (contract v0.3 proposal): `due_at` is null when a task has no deadline. When the student
// gave only a date, `due_date_only` is true and `due_at` is 23:59 of that day in the student's time zone.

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
    val priority: TaskPriorityDto = TaskPriorityDto.MEDIUM,
    val status: TaskStatusDto = TaskStatusDto.TODO,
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
    val priority: TaskPriorityDto = TaskPriorityDto.MEDIUM,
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
    val priority: TaskPriorityDto? = null,
    val status: TaskStatusDto? = null,
)
