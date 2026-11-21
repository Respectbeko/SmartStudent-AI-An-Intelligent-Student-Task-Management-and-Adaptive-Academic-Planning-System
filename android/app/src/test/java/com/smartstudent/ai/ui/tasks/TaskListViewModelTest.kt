package com.smartstudent.ai.ui.tasks

import com.smartstudent.ai.data.repository.FakeTaskRepository
import com.smartstudent.ai.data.repository.TaskRepository
import com.smartstudent.ai.data.repository.sampleTasks
import com.smartstudent.ai.domain.model.Task
import com.smartstudent.ai.domain.model.TaskDeadlineOrder
import com.smartstudent.ai.domain.model.TaskStatus
import com.smartstudent.ai.testing.MainDispatcherRule
import com.smartstudent.ai.ui.common.UiState
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.flow.flowOf
import kotlinx.coroutines.launch
import kotlinx.coroutines.test.UnconfinedTestDispatcher
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import java.time.LocalDate

@OptIn(ExperimentalCoroutinesApi::class)
class TaskListViewModelTest {

    @get:Rule
    val mainDispatcherRule = MainDispatcherRule()

    @Test
    fun `loads all tasks sorted by due date`() = runTest {
        val viewModel = TaskListViewModel(FakeTaskRepository(latencyMillis = 0))
        backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) { viewModel.uiState.collect {} }

        val tasks = (viewModel.uiState.value.tasks as UiState.Success).data
        assertEquals(6, tasks.size)
        assertEquals(tasks.sortedWith(TaskDeadlineOrder), tasks)
    }

    @Test
    fun `done filter shows only completed tasks`() = runTest {
        val viewModel = TaskListViewModel(FakeTaskRepository(latencyMillis = 0))
        backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) { viewModel.uiState.collect {} }

        viewModel.onFilterSelected(TaskFilter.DONE)

        val state = viewModel.uiState.value
        assertEquals(TaskFilter.DONE, state.filter)
        val tasks = (state.tasks as UiState.Success).data
        assertTrue(tasks.isNotEmpty() && tasks.all { it.status == TaskStatus.DONE })
    }

    @Test
    fun `no tasks gives Empty state`() = runTest {
        val viewModel = TaskListViewModel(StubRepository { flowOf(emptyList()) })
        backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) { viewModel.uiState.collect {} }

        assertEquals(UiState.Empty, viewModel.uiState.value.tasks)
    }

    @Test
    fun `repository failure gives Error, retry recovers`() = runTest {
        var fail = true
        val repository = StubRepository {
            flow {
                if (fail) error("network down")
                emit(listOf(sampleTask()))
            }
        }
        val viewModel = TaskListViewModel(repository)
        backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) { viewModel.uiState.collect {} }

        assertTrue(viewModel.uiState.value.tasks is UiState.Error)

        fail = false
        viewModel.retry()

        assertTrue(viewModel.uiState.value.tasks is UiState.Success)
    }

    private class StubRepository(private val source: () -> Flow<List<Task>>) : TaskRepository {
        override fun observeTasks(): Flow<List<Task>> = source()
        override suspend fun getTask(id: String): Task? = null
    }

    private fun sampleTask() = sampleTasks(LocalDate.of(2026, 1, 15)).first()
}
