package com.smartstudent.ai.ui.tasks.detail

import com.smartstudent.ai.data.AppException
import com.smartstudent.ai.data.repository.FakeTaskRepository
import com.smartstudent.ai.data.repository.sampleTasks
import com.smartstudent.ai.domain.model.Task
import com.smartstudent.ai.domain.model.TaskStatus
import com.smartstudent.ai.testing.MainDispatcherRule
import com.smartstudent.ai.testing.StubTaskRepository
import com.smartstudent.ai.ui.common.UiState
import com.smartstudent.ai.ui.common.UserMessage
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.flow.flowOf
import kotlinx.coroutines.launch
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.UnconfinedTestDispatcher
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import java.time.Clock
import java.time.LocalDate
import java.time.ZoneOffset

@OptIn(ExperimentalCoroutinesApi::class)
class TaskDetailViewModelTest {

    @get:Rule
    val mainDispatcherRule = MainDispatcherRule()

    private val today = LocalDate.of(2026, 1, 15)
    private val tasks = sampleTasks(today)

    private fun fakeRepository() = FakeTaskRepository(
        Clock.fixed(today.atStartOfDay().toInstant(ZoneOffset.UTC), ZoneOffset.UTC),
        latencyMillis = 0,
    )

    private fun TestScope.collect(viewModel: TaskDetailViewModel) {
        backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) { viewModel.uiState.collect {} }
    }

    @Test
    fun `existing task gives Success`() = runTest {
        val viewModel = TaskDetailViewModel("2", fakeRepository())
        collect(viewModel)

        assertEquals(UiState.Success(tasks[1]), viewModel.uiState.value.task)
    }

    @Test
    fun `missing task gives Empty`() = runTest {
        val viewModel = TaskDetailViewModel("nope", StubTaskRepository(observeOne = { flowOf(null) }))
        collect(viewModel)

        assertEquals(UiState.Empty, viewModel.uiState.value.task)
    }

    @Test
    fun `failure gives Error, retry recovers`() = runTest {
        var fail = true
        val viewModel = TaskDetailViewModel(
            "1",
            StubTaskRepository(observeOne = { flow { if (fail) throw AppException.Network() else emit(tasks[0]) } }),
        )
        collect(viewModel)
        assertEquals(UiState.Error(UserMessage.Network), viewModel.uiState.value.task)

        fail = false
        viewModel.retry()

        assertEquals(UiState.Success(tasks[0]), viewModel.uiState.value.task)
    }

    @Test
    fun `retry cancels the in-flight load so a stale response cannot win`() = runTest {
        val slowFirst = CompletableDeferred<Task?>()
        val fastSecond = CompletableDeferred<Task?>()
        val responses = ArrayDeque(listOf(slowFirst, fastSecond))
        val viewModel = TaskDetailViewModel(
            "1",
            StubTaskRepository(observeOne = { val next = responses.removeFirst(); flow { emit(next.await()) } }),
        )
        collect(viewModel)

        viewModel.retry()
        fastSecond.complete(tasks[0])
        slowFirst.complete(tasks[5]) // arrives late; must be ignored

        assertEquals(UiState.Success(tasks[0]), viewModel.uiState.value.task)
    }

    @Test
    fun `status change is reflected in the shown task`() = runTest {
        val viewModel = TaskDetailViewModel("2", fakeRepository())
        collect(viewModel)

        viewModel.setStatus(TaskStatus.DONE)

        val state = viewModel.uiState.value
        assertEquals(TaskStatus.DONE, (state.task as UiState.Success).data.status)
        assertFalse(state.isWorking)
        assertNull(state.actionError)
    }

    @Test
    fun `failed action shows an error that can be dismissed`() = runTest {
        val viewModel = TaskDetailViewModel(
            "1",
            StubTaskRepository(
                observeOne = { flowOf(tasks[0]) },
                status = { _, _ -> throw AppException.Network() },
            ),
        )
        collect(viewModel)

        viewModel.setStatus(TaskStatus.DONE)
        assertEquals(UserMessage.Network, viewModel.uiState.value.actionError)
        assertFalse(viewModel.uiState.value.isWorking)

        viewModel.dismissActionError()
        assertNull(viewModel.uiState.value.actionError)
    }

    @Test
    fun `delete marks the screen as deleted and ignores later actions`() = runTest {
        var deletes = 0
        val viewModel = TaskDetailViewModel(
            "1",
            StubTaskRepository(observeOne = { flowOf(tasks[0]) }, delete = { deletes++ }),
        )
        collect(viewModel)

        viewModel.delete()
        viewModel.delete()

        assertTrue(viewModel.uiState.value.deleted)
        assertEquals(1, deletes)
    }

    @Test
    fun `after delete the task stays shown instead of not-found while the screen closes`() = runTest {
        val shown = MutableStateFlow<Task?>(tasks[0])
        val viewModel = TaskDetailViewModel("1", StubTaskRepository(observeOne = { shown }, delete = {}))
        collect(viewModel)

        viewModel.delete()
        // The repository reports the deletion after the delete call returned, as a real backend flow may.
        shown.value = null

        val state = viewModel.uiState.value
        assertTrue(state.deleted)
        assertEquals(UiState.Success(tasks[0]), state.task)
    }

    @Test
    fun `task gone before the delete call returns still shows the task, not not-found`() = runTest {
        val shown = MutableStateFlow<Task?>(tasks[0])
        val response = CompletableDeferred<Unit>()
        val viewModel = TaskDetailViewModel(
            "1",
            StubTaskRepository(
                observeOne = { shown },
                // Like a repository that updates its cache first and then waits for the server.
                delete = { shown.value = null; response.await() },
            ),
        )
        collect(viewModel)

        viewModel.delete()
        assertEquals(UiState.Success(tasks[0]), viewModel.uiState.value.task)
        assertFalse(viewModel.uiState.value.deleted)

        response.complete(Unit)
        assertTrue(viewModel.uiState.value.deleted)
        assertEquals(UiState.Success(tasks[0]), viewModel.uiState.value.task)
    }

    @Test
    fun `failed delete shows the error and the real task state again`() = runTest {
        val shown = MutableStateFlow<Task?>(tasks[0])
        val viewModel = TaskDetailViewModel(
            "1",
            StubTaskRepository(observeOne = { shown }, delete = { shown.value = null; throw AppException.NotFound() }),
        )
        collect(viewModel)

        viewModel.delete()

        val state = viewModel.uiState.value
        assertFalse(state.deleted)
        assertFalse(state.isWorking)
        assertEquals(UserMessage.NotFound, state.actionError)
        assertEquals(UiState.Empty, state.task)
    }

    @Test
    fun `failed delete keeps the task when it still exists`() = runTest {
        val viewModel = TaskDetailViewModel(
            "1",
            StubTaskRepository(observeOne = { flowOf(tasks[0]) }, delete = { throw AppException.Network() }),
        )
        collect(viewModel)

        viewModel.delete()

        val state = viewModel.uiState.value
        assertEquals(UiState.Success(tasks[0]), state.task)
        assertFalse(state.deleted)
        assertEquals(UserMessage.Network, state.actionError)
    }
}
