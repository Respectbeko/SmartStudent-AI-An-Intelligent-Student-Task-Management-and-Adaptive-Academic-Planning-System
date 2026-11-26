package com.smartstudent.ai.data.repository

import com.smartstudent.ai.data.AppException
import com.smartstudent.ai.domain.model.ConfirmedProposal
import com.smartstudent.ai.domain.model.TaskDraft
import com.smartstudent.ai.domain.model.TaskPriority
import com.smartstudent.ai.domain.model.TaskStatus
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.Clock
import java.time.LocalDate
import java.time.LocalTime
import java.time.ZoneOffset

class FakeTaskRepositoryTest {

    private val today = LocalDate.of(2026, 1, 15)
    private val clock = Clock.fixed(today.atStartOfDay().toInstant(ZoneOffset.UTC), ZoneOffset.UTC)
    private val repository = FakeTaskRepository(clock, latencyMillis = 0)

    @Test
    fun `create trims fields, starts as TODO and shows up in observeTasks`() = runTest {
        val created = repository.createTask(
            TaskDraft(title = "  Essay draft ", course = " HIST 110 ", dueDate = today.plusDays(2), priority = TaskPriority.HIGH),
        )

        assertEquals("Essay draft", created.title)
        assertEquals("HIST 110", created.course)
        assertEquals(TaskStatus.TODO, created.status)
        assertEquals(today.plusDays(2).atTime(23, 59), created.dueAt)
        assertTrue(created.dueDateOnly)
        assertTrue(created.id !in sampleTasks(today).map { it.id })
        assertEquals(created, repository.observeTasks().first().last())
    }

    @Test
    fun `each created task gets a new id`() = runTest {
        val a = repository.createTask(TaskDraft(title = "A"))
        val b = repository.createTask(TaskDraft(title = "B"))
        assertFalse(a.id == b.id)
    }

    @Test
    fun `update replaces editable fields and keeps the status`() = runTest {
        val updated = repository.updateTask(
            "1",
            TaskDraft(title = "New title", dueDate = today, dueTime = LocalTime.of(9, 30)),
        )

        assertEquals("New title", updated.title)
        assertEquals("", updated.course)
        assertEquals(today.atTime(9, 30), updated.dueAt)
        assertFalse(updated.dueDateOnly)
        assertEquals(TaskStatus.IN_PROGRESS, updated.status)
        assertEquals(updated, repository.observeTask("1").first())
    }

    @Test
    fun `update without a date removes the deadline`() = runTest {
        val updated = repository.updateTask("2", TaskDraft(title = "Read chapter 7"))
        assertNull(updated.dueAt)
        assertFalse(updated.dueDateOnly)
    }

    @Test
    fun `setStatus changes only the status`() = runTest {
        val before = repository.getTask("2")!!
        val after = repository.setStatus("2", TaskStatus.DONE)
        assertEquals(before.copy(status = TaskStatus.DONE), after)
    }

    @Test
    fun `delete removes the task and observeTask emits null`() = runTest {
        repository.deleteTask("3")

        assertNull(repository.observeTask("3").first())
        assertEquals(5, repository.observeTasks().first().size)
    }

    @Test(expected = AppException.NotFound::class)
    fun `updating an unknown task throws NotFound`() = runTest {
        repository.updateTask("missing", TaskDraft(title = "x"))
    }

    @Test
    fun `deleting a task that's already gone succeeds`() = runTest {
        repository.deleteTask("3")
        repository.deleteTask("3")

        assertEquals(5, repository.observeTasks().first().size)
    }

    @Test
    fun `confirming proposals creates TODO tasks in request order`() = runTest {
        val created = repository.confirmProposals(
            listOf(
                ConfirmedProposal("p1", TaskDraft(title = "Lab report 1", course = "CS 302")),
                ConfirmedProposal("p2", TaskDraft(title = " Midterm ", dueDate = today.plusDays(10))),
            ),
        )

        assertEquals(listOf("Lab report 1", "Midterm"), created.map { it.title })
        assertTrue(created.all { it.status == TaskStatus.TODO })
        assertEquals(2, created.map { it.id }.toSet().size)
        assertEquals(created, repository.observeTasks().first().takeLast(2))
    }

    @Test
    fun `create and update keep the estimate, and an update without one clears it`() = runTest {
        val created = repository.createTask(TaskDraft(title = "Essay", estimatedMinutes = 90))
        assertEquals(90, created.estimatedMinutes)

        assertEquals(45, repository.updateTask(created.id, TaskDraft(title = "Essay", estimatedMinutes = 45)).estimatedMinutes)
        assertNull(repository.updateTask(created.id, TaskDraft(title = "Essay")).estimatedMinutes)
    }
}
