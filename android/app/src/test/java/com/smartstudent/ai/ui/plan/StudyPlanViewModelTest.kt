package com.smartstudent.ai.ui.plan

import androidx.lifecycle.SavedStateHandle
import com.smartstudent.ai.data.AppException
import com.smartstudent.ai.domain.model.PlanGeneration
import com.smartstudent.ai.domain.model.StudyPlan
import com.smartstudent.ai.domain.model.StudyPlanStatus
import com.smartstudent.ai.domain.model.StudySession
import com.smartstudent.ai.domain.model.Task
import com.smartstudent.ai.domain.model.TaskPriority
import com.smartstudent.ai.domain.model.TaskStatus
import com.smartstudent.ai.testing.MainDispatcherRule
import com.smartstudent.ai.testing.StubStudyPlanRepository
import com.smartstudent.ai.testing.StubTaskRepository
import com.smartstudent.ai.ui.common.UiState
import com.smartstudent.ai.ui.common.UserMessage
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.flow.flowOf
import kotlinx.coroutines.launch
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.UnconfinedTestDispatcher
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import java.time.LocalDate
import java.time.LocalDateTime

@OptIn(ExperimentalCoroutinesApi::class)
class StudyPlanViewModelTest {

    @get:Rule
    val mainDispatcherRule = MainDispatcherRule()

    private val monday = LocalDate.of(2026, 11, 30)

    private fun plan(id: String, status: StudyPlanStatus = StudyPlanStatus.PROPOSED) = StudyPlan(
        id = id,
        status = status,
        sessions = listOf(StudySession("s-$id", "1", "Read chapter 4", monday.atTime(9, 0), monday.atTime(10, 30))),
        startDate = monday,
        endDate = monday.plusDays(6),
    )

    private fun task(id: String, dueAt: LocalDateTime?, status: TaskStatus = TaskStatus.TODO) =
        Task(id, "Task $id", "", "", dueAt, TaskPriority.MEDIUM, status)

    private fun TestScope.viewModel(
        repository: StubStudyPlanRepository,
        tasks: StubTaskRepository = StubTaskRepository(observeAll = { flowOf(emptyList()) }),
        savedState: SavedStateHandle = SavedStateHandle(),
        maxPolls: Int = StudyPlanViewModel.MAX_POLLS,
    ): StudyPlanViewModel {
        val viewModel = StudyPlanViewModel(repository, tasks, savedState, maxPolls = maxPolls)
        backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) { viewModel.uiState.collect {} }
        return viewModel
    }

    @Test
    fun `without a confirmed plan the tab is empty and a new plan can be started`() = runTest {
        val viewModel = viewModel(StubStudyPlanRepository(current = { null }))

        val state = viewModel.uiState.value
        assertEquals(UiState.Empty, state.current)
        assertTrue(state.canStartNew)
    }

    @Test
    fun `a started job is polled until the suggested plan is ready, which is then shown for review`() = runTest {
        var polls = 0
        val savedState = SavedStateHandle()
        val viewModel = viewModel(
            StubStudyPlanRepository(
                generation = { if (++polls < 3) PlanGeneration.Running else PlanGeneration.Succeeded("p1") },
                get = { plan(it) },
            ),
            savedState = savedState,
        )

        viewModel.onGenerationStarted("j1")
        assertTrue(viewModel.uiState.value.isGenerating)
        assertFalse(viewModel.uiState.value.canStartNew)
        assertEquals("j1", savedState[StudyPlanViewModel.KEY_JOB])

        advanceTimeBy(StudyPlanViewModel.POLL_INTERVAL_MILLIS * 2 + 1)
        assertTrue("Still running after 2 polls", viewModel.uiState.value.isGenerating)
        advanceUntilIdle()

        val state = viewModel.uiState.value
        assertEquals(3, polls)
        assertFalse(state.isGenerating)
        assertEquals("p1", (state.proposal as UiState.Success).data.plan.id)
        assertNull(savedState[StudyPlanViewModel.KEY_JOB])
        assertEquals("p1", savedState[StudyPlanViewModel.KEY_PROPOSAL])
    }

    @Test
    fun `a failed job shows the planner's reason, or a generic one`() = runTest {
        val withReason = viewModel(StubStudyPlanRepository(generation = { PlanGeneration.Failed("No open tasks to plan.") }))
        withReason.onGenerationStarted("j1")
        advanceUntilIdle()
        assertEquals(UserMessage.Text("No open tasks to plan."), withReason.uiState.value.message)
        assertFalse(withReason.uiState.value.isGenerating)
        assertNull(withReason.uiState.value.proposal)

        val withoutReason = viewModel(StubStudyPlanRepository(generation = { PlanGeneration.Failed(null) }))
        withoutReason.onGenerationStarted("j2")
        advanceUntilIdle()
        assertEquals(UserMessage.PlanFailed, withoutReason.uiState.value.message)
    }

    @Test
    fun `the app stops waiting after the poll limit`() = runTest {
        var polls = 0
        val viewModel = viewModel(StubStudyPlanRepository(generation = { polls++; PlanGeneration.Running }), maxPolls = 4)

        viewModel.onGenerationStarted("j1")
        advanceUntilIdle()

        assertEquals(4, polls)
        assertEquals(UserMessage.PlanTimedOut, viewModel.uiState.value.message)
        assertFalse(viewModel.uiState.value.isGenerating)
    }

    @Test
    fun `a short loss of connection doesn't end the wait, a long one does`() = runTest {
        var polls = 0
        val shortLoss = viewModel(
            StubStudyPlanRepository(
                generation = { if (++polls <= 2) throw AppException.Network() else PlanGeneration.Succeeded("p1") },
                get = { plan(it) },
            ),
        )
        shortLoss.onGenerationStarted("j1")
        advanceUntilIdle()
        assertTrue(shortLoss.uiState.value.proposal is UiState.Success)

        val longLoss = viewModel(StubStudyPlanRepository(generation = { throw AppException.Network() }))
        longLoss.onGenerationStarted("j2")
        advanceUntilIdle()
        assertEquals(UserMessage.Network, longLoss.uiState.value.message)
        assertFalse(longLoss.uiState.value.isGenerating)
    }

    @Test
    fun `an unknown job ends the wait with the planning failure message`() = runTest {
        val viewModel = viewModel(StubStudyPlanRepository(generation = { throw AppException.NotFound() }))

        viewModel.onGenerationStarted("j1")
        advanceUntilIdle()

        assertEquals(UserMessage.PlanFailed, viewModel.uiState.value.message)
    }

    @Test
    fun `after process death the job is polled again and the suggested plan reloaded`() = runTest {
        val waiting = viewModel(
            StubStudyPlanRepository(generation = { PlanGeneration.Succeeded("p2") }, get = { plan(it) }),
            savedState = SavedStateHandle(mapOf(StudyPlanViewModel.KEY_JOB to "j1")),
        )
        assertTrue(waiting.uiState.value.isGenerating)
        advanceUntilIdle()
        assertEquals("p2", (waiting.uiState.value.proposal as UiState.Success).data.plan.id)

        val reviewing = viewModel(
            StubStudyPlanRepository(get = { plan(it) }),
            savedState = SavedStateHandle(mapOf(StudyPlanViewModel.KEY_PROPOSAL to "p3")),
        )
        assertEquals("p3", (reviewing.uiState.value.proposal as UiState.Success).data.plan.id)
    }

    @Test
    fun `a restored suggested plan that expired is dropped with a message`() = runTest {
        val savedState = SavedStateHandle(mapOf(StudyPlanViewModel.KEY_PROPOSAL to "p1"))
        val viewModel = viewModel(StubStudyPlanRepository(get = { throw AppException.Expired() }), savedState = savedState)

        assertNull(viewModel.uiState.value.proposal)
        assertEquals(UserMessage.PlanExpired, viewModel.uiState.value.message)
        assertNull(savedState[StudyPlanViewModel.KEY_PROPOSAL])
    }

    @Test
    fun `confirming makes the suggested plan the current one`() = runTest {
        val savedState = SavedStateHandle(mapOf(StudyPlanViewModel.KEY_PROPOSAL to "p1"))
        var confirmed: String? = null
        val viewModel = viewModel(
            StubStudyPlanRepository(
                current = { plan("old", StudyPlanStatus.CONFIRMED) },
                get = { plan(it) },
                confirm = { confirmed = it; plan(it, StudyPlanStatus.CONFIRMED) },
            ),
            savedState = savedState,
        )

        viewModel.confirm()

        val state = viewModel.uiState.value
        assertEquals("p1", confirmed)
        assertNull(state.proposal)
        assertEquals("p1", (state.current as UiState.Success).data.plan.id)
        assertEquals(PlanNotice.CONFIRMED, state.notice)
        assertNull(savedState[StudyPlanViewModel.KEY_PROPOSAL])
        assertFalse(state.isBusy)
    }

    @Test
    fun `confirming an expired plan drops it, and other failures keep it for another try`() = runTest {
        val expired = viewModel(
            StubStudyPlanRepository(get = { plan(it) }, confirm = { throw AppException.Expired() }),
            savedState = SavedStateHandle(mapOf(StudyPlanViewModel.KEY_PROPOSAL to "p1")),
        )
        expired.confirm()
        assertNull(expired.uiState.value.proposal)
        assertEquals(UserMessage.PlanExpired, expired.uiState.value.message)

        val offline = viewModel(
            StubStudyPlanRepository(get = { plan(it) }, confirm = { throw AppException.Network() }),
            savedState = SavedStateHandle(mapOf(StudyPlanViewModel.KEY_PROPOSAL to "p1")),
        )
        offline.confirm()
        assertTrue(offline.uiState.value.proposal is UiState.Success)
        assertEquals(UserMessage.Network, offline.uiState.value.message)
        assertFalse(offline.uiState.value.isConfirming)
    }

    @Test
    fun `discarding drops the suggested plan and keeps the current one`() = runTest {
        var discarded: String? = null
        val viewModel = viewModel(
            StubStudyPlanRepository(
                current = { plan("old", StudyPlanStatus.CONFIRMED) },
                get = { plan(it) },
                discard = { discarded = it },
            ),
            savedState = SavedStateHandle(mapOf(StudyPlanViewModel.KEY_PROPOSAL to "p1")),
        )

        viewModel.discard()

        val state = viewModel.uiState.value
        assertEquals("p1", discarded)
        assertNull(state.proposal)
        assertEquals("old", (state.current as UiState.Success).data.plan.id)
        assertEquals(PlanNotice.DISCARDED, state.notice)
    }

    @Test
    fun `the plan shows open deadlines in its period next to the sessions, day by day`() = runTest {
        val tasks = listOf(
            task("1", monday.atTime(17, 0)),
            task("2", monday.plusDays(2).atTime(23, 59)),
            task("3", monday.plusDays(1).atTime(12, 0), status = TaskStatus.DONE),
            task("4", monday.plusDays(20).atTime(12, 0)),
            task("5", null),
        )
        val viewModel = viewModel(
            StubStudyPlanRepository(current = { plan("p1", StudyPlanStatus.CONFIRMED) }),
            tasks = StubTaskRepository(observeAll = { flowOf(tasks) }),
        )

        val days = (viewModel.uiState.value.current as UiState.Success).data.days
        assertEquals(listOf(monday, monday.plusDays(2)), days.map { it.date })
        assertEquals(listOf("1"), days[0].deadlines.map { it.id })
        assertEquals(listOf("s-p1"), days[0].sessions.map { it.id })
        assertEquals(listOf("2"), days[1].deadlines.map { it.id })
        assertTrue(days[1].sessions.isEmpty())
    }

    @Test
    fun `when the tasks can't be loaded the plan is still shown, without deadlines, and retry loads them`() = runTest {
        var attempts = 0
        val viewModel = viewModel(
            StubStudyPlanRepository(current = { plan("p1", StudyPlanStatus.CONFIRMED) }),
            tasks = StubTaskRepository(
                observeAll = {
                    flow {
                        if (++attempts == 1) throw AppException.Network()
                        emit(listOf(task("1", monday.atTime(17, 0))))
                    }
                },
            ),
        )

        assertTrue(viewModel.uiState.value.deadlinesUnavailable)
        assertTrue(viewModel.uiState.value.current is UiState.Success)

        viewModel.retry()

        assertFalse(viewModel.uiState.value.deadlinesUnavailable)
        assertEquals(listOf("1"), (viewModel.uiState.value.current as UiState.Success).data.days.first().deadlines.map { it.id })
    }

    @Test
    fun `a failed load of the current plan shows why and can be retried`() = runTest {
        var attempts = 0
        val viewModel = viewModel(
            StubStudyPlanRepository(current = { if (++attempts == 1) throw AppException.Network() else null }),
        )
        assertEquals(UiState.Error(UserMessage.Network), viewModel.uiState.value.current)

        viewModel.retry()

        assertEquals(UiState.Empty, viewModel.uiState.value.current)
    }

    @Test
    fun `pulling to refresh finds a plan confirmed elsewhere and reloads the deadlines`() = runTest {
        var currentCalls = 0
        var taskRefreshes = 0
        val viewModel = viewModel(
            StubStudyPlanRepository(current = { if (++currentCalls == 1) null else plan("p2", StudyPlanStatus.CONFIRMED) }),
            tasks = StubTaskRepository(observeAll = { flowOf(emptyList()) }, refresh = { taskRefreshes++ }),
        )
        assertEquals(UiState.Empty, viewModel.uiState.value.current)

        viewModel.refresh()

        val state = viewModel.uiState.value
        assertEquals("p2", (state.current as UiState.Success).data.plan.id)
        assertEquals(1, taskRefreshes)
        assertFalse(state.isRefreshing)
        assertNull(state.message)
    }

    @Test
    fun `the plan stays shown during a refresh, and a failed refresh keeps it and says why`() = runTest {
        val gate = CompletableDeferred<Unit>()
        var currentCalls = 0
        val viewModel = viewModel(
            StubStudyPlanRepository(
                current = {
                    if (++currentCalls == 1) plan("p1", StudyPlanStatus.CONFIRMED) else { gate.await(); throw AppException.Network() }
                },
            ),
        )

        viewModel.refresh()
        assertTrue(viewModel.uiState.value.isRefreshing)
        assertEquals("p1", (viewModel.uiState.value.current as UiState.Success).data.plan.id)
        viewModel.refresh() // ignored while one is running
        assertEquals(2, currentCalls)

        gate.complete(Unit)

        val state = viewModel.uiState.value
        assertFalse(state.isRefreshing)
        assertEquals(UserMessage.Network, state.message)
        assertEquals("p1", (state.current as UiState.Success).data.plan.id)
    }

    @Test
    fun `a refresh is ignored while a suggested plan is under review`() = runTest {
        var currentCalls = 0
        val viewModel = viewModel(
            StubStudyPlanRepository(current = { currentCalls++; null }, get = { plan(it) }),
            savedState = SavedStateHandle(mapOf(StudyPlanViewModel.KEY_PROPOSAL to "p1")),
        )

        viewModel.refresh()

        assertEquals(1, currentCalls)
        assertFalse(viewModel.uiState.value.isRefreshing)
        assertNull(viewModel.uiState.value.message)
    }

    @Test
    fun `a refresh shows deadlines that couldn't be loaded before`() = runTest {
        var attempts = 0
        val viewModel = viewModel(
            StubStudyPlanRepository(current = { plan("p1", StudyPlanStatus.CONFIRMED) }),
            tasks = StubTaskRepository(
                observeAll = {
                    flow {
                        if (++attempts == 1) throw AppException.Network()
                        emit(listOf(task("1", monday.atTime(17, 0))))
                    }
                },
                refresh = {},
            ),
        )
        assertTrue(viewModel.uiState.value.deadlinesUnavailable)

        viewModel.refresh()

        assertFalse(viewModel.uiState.value.deadlinesUnavailable)
        assertEquals(listOf("1"), (viewModel.uiState.value.current as UiState.Success).data.days.first().deadlines.map { it.id })
    }
}
