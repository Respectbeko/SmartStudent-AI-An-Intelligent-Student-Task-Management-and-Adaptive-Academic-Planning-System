package com.smartstudent.ai.data.repository

import com.smartstudent.ai.domain.model.Task
import com.smartstudent.ai.domain.model.TaskPriority
import com.smartstudent.ai.domain.model.TaskStatus
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.emitAll
import kotlinx.coroutines.flow.flow
import java.time.Clock
import java.time.LocalDate

/**
 * In-memory repository used until the backend task endpoints exist. [latencyMillis] simulates
 * network delay so the Loading state is visible; tests pass 0.
 */
class FakeTaskRepository(
    clock: Clock = Clock.systemDefaultZone(),
    private val latencyMillis: Long = 600,
) : TaskRepository {

    private val tasks = MutableStateFlow(sampleTasks(LocalDate.now(clock)))

    override fun observeTasks(): Flow<List<Task>> = flow {
        if (latencyMillis > 0) delay(latencyMillis)
        emitAll(tasks)
    }

    override suspend fun getTask(id: String): Task? {
        if (latencyMillis > 0) delay(latencyMillis)
        return tasks.value.firstOrNull { it.id == id }
    }
}

/** Deterministic sample data relative to [today]; also used by Compose previews. */
fun sampleTasks(today: LocalDate): List<Task> = listOf(
    Task(
        id = "1",
        title = "Linear Algebra problem set 4",
        course = "MATH 201",
        description = "Exercises 4.1 to 4.6. Show all steps.",
        dueAt = today.atTime(23, 59),
        priority = TaskPriority.HIGH,
        status = TaskStatus.IN_PROGRESS,
    ),
    Task(
        id = "2",
        title = "Read chapter 7: Process scheduling",
        course = "CS 302",
        description = "Scheduling algorithms and synchronization primitives.",
        dueAt = today.plusDays(1).atTime(9, 0),
        priority = TaskPriority.MEDIUM,
        status = TaskStatus.TODO,
    ),
    Task(
        id = "3",
        title = "Group project sprint review",
        course = "SE 410",
        description = "Prepare a demo of the Android client.",
        dueAt = today.plusDays(3).atTime(14, 0),
        priority = TaskPriority.HIGH,
        status = TaskStatus.TODO,
    ),
    Task(
        id = "4",
        title = "Lab report: Ohm's law",
        course = "PHYS 102",
        description = "Include the error analysis section.",
        dueAt = today.minusDays(1).atTime(17, 0),
        priority = TaskPriority.MEDIUM,
        status = TaskStatus.TODO,
    ),
    Task(
        id = "5",
        title = "Essay outline",
        course = "HIST 110",
        description = "Thesis statement plus three supporting arguments.",
        dueAt = today.minusDays(2).atTime(12, 0),
        priority = TaskPriority.LOW,
        status = TaskStatus.DONE,
    ),
    Task(
        id = "6",
        title = "Database normalization quiz",
        course = "CS 305",
        description = "Covers 1NF through BCNF.",
        dueAt = today.plusDays(6).atTime(10, 0),
        priority = TaskPriority.LOW,
        status = TaskStatus.TODO,
    ),
)
