package com.smartstudent.ai.ui.tasks

import com.smartstudent.ai.data.AppException
import com.smartstudent.ai.data.repository.FakeTaskRepository
import com.smartstudent.ai.data.repository.sampleTasks
import com.smartstudent.ai.domain.model.TaskDeadlineOrder
import com.smartstudent.ai.domain.model.TaskStatus
import com.smartstudent.ai.testing.MainDispatcherRule
import com.smartstudent.ai.testing.StubTaskRepository
import com.smartstudent.ai.ui.common.UiState
import com.smartstudent.ai.ui.common.UserMessage
import kotlinx.coroutines.ExperimentalCoroutinesApi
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
        val viewModel = TaskListViewModel(StubTaskRepository(observeAll = { flowOf(emptyList()) }))
        backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) { viewModel.uiState.collect {} }

        assertEquals(UiState.Empty, viewModel.uiState.value.tasks)
    }

    @Test
    fun `repository failure gives Error, retry recovers`() = runTest {
        var fail = true
        val repository = StubTaskRepository(
            observeAll = {
                flow {
                    if (fail) throw AppException.Network()
                    emit(listOf(sampleTask()))
                }
            },
        )
        val viewModel = TaskListViewModel(repository)
        backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) { viewModel.uiState.collect {} }

        // The error says why, instead of the generic text.
        assertEquals(UiState.Error(UserMessage.Network), viewModel.uiState.value.tasks)

        fail = false
        viewModel.retry()

        assertTrue(viewModel.uiState.value.tasks is UiState.Success)
    }

    private fun sampleTask() = sampleTasks(LocalDate.of(2026, 1, 15)).first()
}
