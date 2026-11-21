package com.smartstudent.ai.data.remote

import com.smartstudent.ai.data.remote.dto.TaskCreateRequest
import com.smartstudent.ai.data.remote.dto.TaskDto
import com.smartstudent.ai.data.remote.dto.TaskPriorityDto
import com.smartstudent.ai.data.remote.dto.TaskStatusDto
import com.smartstudent.ai.domain.model.Task
import com.smartstudent.ai.domain.model.TaskPriority
import com.smartstudent.ai.domain.model.TaskStatus
import java.time.LocalDateTime
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter

// The backend speaks UTC instants; the app shows local wall-clock time.

fun parseInstantToLocal(isoDateTime: String, zone: ZoneId): LocalDateTime =
    OffsetDateTime.parse(isoDateTime).atZoneSameInstant(zone).toLocalDateTime()

fun formatLocalAsInstant(local: LocalDateTime, zone: ZoneId): String =
    local.atZone(zone).toOffsetDateTime().format(DateTimeFormatter.ISO_OFFSET_DATE_TIME)

fun TaskDto.toDomain(zone: ZoneId = ZoneId.systemDefault()): Task = Task(
    id = id,
    title = title,
    course = course.orEmpty(),
    description = description.orEmpty(),
    dueAt = dueAt?.let { parseInstantToLocal(it, zone) },
    priority = priority.toDomain(),
    status = status.toDomain(),
    dueDateOnly = dueAt != null && dueDateOnly,
)

fun TaskPriorityDto.toDomain(): TaskPriority = when (this) {
    TaskPriorityDto.LOW -> TaskPriority.LOW
    TaskPriorityDto.MEDIUM -> TaskPriority.MEDIUM
    TaskPriorityDto.HIGH -> TaskPriority.HIGH
}

fun TaskPriority.toDto(): TaskPriorityDto = when (this) {
    TaskPriority.LOW -> TaskPriorityDto.LOW
    TaskPriority.MEDIUM -> TaskPriorityDto.MEDIUM
    TaskPriority.HIGH -> TaskPriorityDto.HIGH
}

fun TaskStatusDto.toDomain(): TaskStatus = when (this) {
    TaskStatusDto.TODO -> TaskStatus.TODO
    TaskStatusDto.IN_PROGRESS -> TaskStatus.IN_PROGRESS
    TaskStatusDto.DONE -> TaskStatus.DONE
}

fun TaskStatus.toDto(): TaskStatusDto = when (this) {
    TaskStatus.TODO -> TaskStatusDto.TODO
    TaskStatus.IN_PROGRESS -> TaskStatusDto.IN_PROGRESS
    TaskStatus.DONE -> TaskStatusDto.DONE
}

fun Task.toCreateRequest(zone: ZoneId = ZoneId.systemDefault()): TaskCreateRequest = TaskCreateRequest(
    title = title,
    description = description.ifBlank { null },
    course = course.ifBlank { null },
    dueAt = dueAt?.let { formatLocalAsInstant(it, zone) },
    dueDateOnly = dueAt != null && dueDateOnly,
    priority = priority.toDto(),
)
