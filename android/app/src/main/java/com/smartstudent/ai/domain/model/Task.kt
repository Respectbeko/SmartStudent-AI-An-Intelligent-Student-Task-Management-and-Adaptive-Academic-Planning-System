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
    val dueAt: LocalDateTime,
    val priority: TaskPriority,
    val status: TaskStatus,
)

enum class TaskPriority { LOW, MEDIUM, HIGH }

enum class TaskStatus { TODO, IN_PROGRESS, DONE }
