package com.smartstudent.ai.data.remote.dto

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

// Wire format agreed with the backend: see docs/api-contract.md (repo root).
// All timestamps are ISO-8601 strings with a UTC offset, e.g. "2026-11-20T23:59:00Z".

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
    @SerialName("due_at") val dueAt: String,
    val priority: TaskPriorityDto = TaskPriorityDto.MEDIUM,
    val status: TaskStatusDto = TaskStatusDto.TODO,
    @SerialName("created_at") val createdAt: String,
    @SerialName("updated_at") val updatedAt: String,
)

/** Body of `POST /tasks`. */
@Serializable
data class TaskCreateRequest(
    val title: String,
    val description: String? = null,
    val course: String? = null,
    @SerialName("due_at") val dueAt: String,
    val priority: TaskPriorityDto = TaskPriorityDto.MEDIUM,
)

/** Body of `PATCH /tasks/{id}`: only non-null fields are sent and changed. */
@Serializable
data class TaskUpdateRequest(
    val title: String? = null,
    val description: String? = null,
    val course: String? = null,
    @SerialName("due_at") val dueAt: String? = null,
    val priority: TaskPriorityDto? = null,
    val status: TaskStatusDto? = null,
)
