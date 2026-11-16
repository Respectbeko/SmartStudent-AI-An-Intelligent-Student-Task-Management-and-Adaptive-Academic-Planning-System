package com.smartstudent.ai.ui.tasks.detail

import com.smartstudent.ai.data.repository.TaskRepository
import com.smartstudent.ai.data.repository.sampleTasks
import com.smartstudent.ai.domain.model.Task
import com.smartstudent.ai.testing.MainDispatcherRule
import com.smartstudent.ai.ui.common.UiState
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.emptyFlow
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import java.time.LocalDate

class TaskDetailViewModelTest {

    @get:Rule
    val mainDispatcherRule = MainDispatcherRule()

    private val tasks = sampleTasks(LocalDate.of(2026, 1, 15))

    private class StubRepository(private val get: suspend (String) -> Task?) : TaskRepository {
        override fun observeTasks(): Flow<List<Task>> = emptyFlow()
        override suspend fun getTask(id: String): Task? = get(id)
    }

    @Test
    fun `existing task gives Success`() = runTest {
        val viewModel = TaskDetailViewModel("2", StubRepository { id -> tasks.first { it.id == id } })

        assertEquals(UiState.Success(tasks[1]), viewModel.uiState.value)
    }

    @Test
    fun `missing task gives Empty`() = runTest {
        val viewModel = TaskDetailViewModel("nope", StubRepository { null })

        assertEquals(UiState.Empty, viewModel.uiState.value)
    }

    @Test
    fun `failure gives Error`() = runTest {
        val viewModel = TaskDetailViewModel("1", StubRepository { error("network down") })

        assertTrue(viewModel.uiState.value is UiState.Error)
    }

    @Test
    fun `retry cancels the in-flight load so a stale response cannot win`() = runTest {
        val slowFirst = CompletableDeferred<Task?>()
        val fastSecond = CompletableDeferred<Task?>()
        val responses = ArrayDeque(listOf(slowFirst, fastSecond))
        val viewModel = TaskDetailViewModel("1", StubRepository { responses.removeFirst().await() })

        viewModel.retry()
        fastSecond.complete(tasks[0])
        slowFirst.complete(tasks[5]) // arrives late; must be ignored

        assertEquals(UiState.Success(tasks[0]), viewModel.uiState.value)
    }
}
