package com.smartstudent.ai.data.repository

import com.smartstudent.ai.data.AppException
import com.smartstudent.ai.domain.model.ConfirmedProposal
import com.smartstudent.ai.domain.model.Task
import com.smartstudent.ai.domain.model.TaskDraft
import com.smartstudent.ai.domain.model.TaskPriority
import com.smartstudent.ai.domain.model.TaskStatus
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.emitAll
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.update
import java.time.Clock
import java.time.LocalDate

/**
 * In-memory repository used until the backend task endpoints exist. [latencyMillis] simulates
 * network delay so Loading and Saving states are visible; tests pass 0. Changes are lost when
 * the process ends.
 */
class FakeTaskRepository(
    clock: Clock = Clock.systemDefaultZone(),
    private val latencyMillis: Long = 600,
) : TaskRepository {

    private val tasks = MutableStateFlow(sampleTasks(LocalDate.now(clock)))
    private var nextId = tasks.value.size + 1

    override fun observeTasks(): Flow<List<Task>> = flow {
        simulateLatency()
        emitAll(tasks)
    }

    /** The data is already in memory, so there's nothing new to load; it only takes as long as a real load. */
    override suspend fun refreshTasks() = simulateLatency()

    override fun observeTask(id: String): Flow<Task?> = flow {
        simulateLatency()
        emitAll(tasks.map { list -> list.firstOrNull { it.id == id } }.distinctUntilChanged())
    }

    override suspend fun getTask(id: String): Task? {
        simulateLatency()
        return tasks.value.firstOrNull { it.id == id }
    }

    override suspend fun createTask(draft: TaskDraft): Task {
        simulateLatency()
        val task = newTask(draft)
        tasks.update { it + task }
        return task
    }

    override suspend fun confirmProposals(proposals: List<ConfirmedProposal>): List<Task> {
        simulateLatency()
        val created = proposals.map { newTask(it.draft) }
        tasks.update { it + created }
        return created
    }

    private fun newTask(draft: TaskDraft): Task = Task(
        id = (nextId++).toString(),
        title = draft.title.trim(),
        course = draft.course.trim(),
        description = draft.description.trim(),
        dueAt = draft.dueAt,
        dueDateOnly = draft.dueDateOnly,
        priority = draft.priority,
        status = TaskStatus.TODO,
        category = draft.category,
        estimatedMinutes = draft.estimatedMinutes,
    )

    override suspend fun updateTask(id: String, draft: TaskDraft): Task = modify(id) {
        it.copy(
            title = draft.title.trim(),
            course = draft.course.trim(),
            description = draft.description.trim(),
            dueAt = draft.dueAt,
            dueDateOnly = draft.dueDateOnly,
            priority = draft.priority,
            category = draft.category ?: it.category,
            estimatedMinutes = draft.estimatedMinutes,
        )
    }

    override suspend fun setStatus(id: String, status: TaskStatus): Task = modify(id) { it.copy(status = status) }

    override suspend fun deleteTask(id: String) {
        simulateLatency()
        tasks.update { list -> list.filterNot { it.id == id } }
    }

    private suspend fun modify(id: String, change: (Task) -> Task): Task {
        simulateLatency()
        val current = tasks.value.firstOrNull { it.id == id } ?: throw AppException.NotFound()
        val updated = change(current)
        tasks.update { list -> list.map { if (it.id == id) updated else it } }
        return updated
    }

    private suspend fun simulateLatency() {
        if (latencyMillis > 0) delay(latencyMillis)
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
