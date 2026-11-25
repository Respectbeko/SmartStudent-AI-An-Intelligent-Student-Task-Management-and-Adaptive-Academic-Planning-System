package com.smartstudent.ai.ui.plan

import androidx.lifecycle.SavedStateHandle
import com.smartstudent.ai.data.AppException
import com.smartstudent.ai.domain.model.AvailabilitySlot
import com.smartstudent.ai.domain.model.StudyPlanRequest
import com.smartstudent.ai.domain.model.Task
import com.smartstudent.ai.domain.model.TaskPriority
import com.smartstudent.ai.domain.model.TaskStatus
import com.smartstudent.ai.testing.MainDispatcherRule
import com.smartstudent.ai.testing.StubAvailabilityRepository
import com.smartstudent.ai.testing.StubStudyPlanRepository
import com.smartstudent.ai.testing.StubTaskRepository
import com.smartstudent.ai.ui.common.UiState
import com.smartstudent.ai.ui.common.UserMessage
import com.smartstudent.ai.ui.plan.availability.AvailabilityViewModel
import com.smartstudent.ai.ui.plan.availability.SlotError
import com.smartstudent.ai.ui.plan.create.PlanPeriodError
import com.smartstudent.ai.ui.plan.create.PlanTasksError
import com.smartstudent.ai.ui.plan.create.StudyPlanCreateViewModel
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.first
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
import java.time.DayOfWeek
import java.time.LocalDate
import java.time.LocalTime

@OptIn(ExperimentalCoroutinesApi::class)
class StudyPlanCreateAndAvailabilityViewModelTest {

    @get:Rule
    val mainDispatcherRule = MainDispatcherRule()

    private val today = LocalDate.of(2026, 11, 25)

    private fun task(id: String, status: TaskStatus = TaskStatus.TODO) =
        Task(id, "Task $id", "", "", today.plusDays(id.toLong()).atTime(12, 0), TaskPriority.MEDIUM, status)

    private fun TestScope.createViewModel(
        plans: StubStudyPlanRepository = StubStudyPlanRepository(),
        tasks: List<Task> = listOf(task("1"), task("2"), task("3", TaskStatus.DONE)),
        availability: StubAvailabilityRepository = StubAvailabilityRepository(),
        savedState: SavedStateHandle = SavedStateHandle(),
    ): StudyPlanCreateViewModel {
        val viewModel = StudyPlanCreateViewModel(
            today = today,
            taskRepository = StubTaskRepository(observeAll = { flowOf(tasks) }),
            planRepository = plans,
            availabilityRepository = availability,
            savedState = savedState,
        )
        backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) { viewModel.uiState.collect {} }
        return viewModel
    }

    @Test
    fun `the form starts with the next seven days, two hours a day and all open tasks`() = runTest {
        val state = createViewModel().uiState.value

        assertEquals(today, state.form.startDate)
        assertEquals(today.plusDays(6), state.form.endDate)
        assertEquals(120, state.form.dailyMinutes)
        assertTrue(state.form.allTasks)
        assertEquals(listOf("1", "2"), (state.tasks as UiState.Success).data.map { it.id })
    }

    @Test
    fun `moving the start keeps the period's length`() = runTest {
        val viewModel = createViewModel()

        viewModel.onStartDateChange(today.plusDays(3))

        assertEquals(today.plusDays(9), viewModel.uiState.value.form.endDate)
    }

    @Test
    fun `starting sends the request and hands over the job id`() = runTest {
        var sent: StudyPlanRequest? = null
        val savedState = SavedStateHandle()
        val viewModel = createViewModel(plans = StubStudyPlanRepository(start = { sent = it; "j1" }), savedState = savedState)

        viewModel.onDailyMinutesChange(null)
        viewModel.onAllTasksChange(false)
        viewModel.onTaskToggle("2")
        viewModel.start()

        assertEquals(StudyPlanRequest(today, today.plusDays(6), dailyStudyMinutes = null, taskIds = listOf("2")), sent)
        assertEquals("j1", viewModel.uiState.value.startedJobId)
        assertFalse(viewModel.uiState.value.canStart)
        assertEquals("j1", savedState[StudyPlanCreateViewModel.KEY_STARTED])
    }

    @Test
    fun `an invalid form isn't sent, and choosing no task is only reported after a start attempt`() = runTest {
        val viewModel = createViewModel(plans = StubStudyPlanRepository(start = { throw AssertionError("must not start") }))

        viewModel.onAllTasksChange(false)
        assertNull(viewModel.uiState.value.errors.tasks)
        viewModel.start()
        assertEquals(PlanTasksError.NONE_SELECTED, viewModel.uiState.value.errors.tasks)

        viewModel.onAllTasksChange(true)
        viewModel.onEndDateChange(today.plusDays(30))
        assertEquals(PlanPeriodError.TOO_LONG, viewModel.uiState.value.errors.period)
        viewModel.start()
        assertNull(viewModel.uiState.value.startedJobId)
    }

    @Test
    fun `tasks that are no longer open aren't sent`() = runTest {
        var sent: StudyPlanRequest? = null
        val viewModel = createViewModel(plans = StubStudyPlanRepository(start = { sent = it; "j1" }))

        viewModel.onAllTasksChange(false)
        viewModel.onTaskToggle("1")
        viewModel.onTaskToggle("3") // done, so not offered
        viewModel.start()

        assertEquals(listOf("1"), sent?.taskIds)
    }

    @Test
    fun `a refused start shows the backend's reason and keeps the form`() = runTest {
        val viewModel = createViewModel(
            plans = StubStudyPlanRepository(start = { throw AppException.Server("There are no open tasks to plan.", 422) }),
        )

        viewModel.start()

        val state = viewModel.uiState.value
        assertEquals(UserMessage.Text("There are no open tasks to plan."), state.startError)
        assertTrue(state.canStart)
        assertNull(state.startedJobId)
    }

    @Test
    fun `the form survives process death`() = runTest {
        val savedState = SavedStateHandle()
        val first = createViewModel(savedState = savedState)
        first.onStartDateChange(today.plusDays(1))
        first.onDailyMinutesChange(null)
        first.onAllTasksChange(false)
        first.onTaskToggle("2")

        val restored = createViewModel(savedState = savedState).uiState.value.form

        assertEquals(today.plusDays(1), restored.startDate)
        assertEquals(today.plusDays(7), restored.endDate)
        assertNull(restored.dailyMinutes)
        assertFalse(restored.allTasks)
        assertEquals(setOf("2"), restored.selectedTaskIds)
    }

    @Test
    fun `the free times are loaded for the hint, and a failure can be retried`() = runTest {
        var attempts = 0
        val slot = AvailabilitySlot(DayOfWeek.MONDAY, LocalTime.of(9, 0), LocalTime.of(12, 0))
        val viewModel = createViewModel(
            availability = StubAvailabilityRepository(get = { if (++attempts == 1) throw AppException.Network() else listOf(slot) }),
        )

        viewModel.loadAvailability()
        assertEquals(UiState.Error(UserMessage.Network), viewModel.uiState.value.availability)
        viewModel.loadAvailability()
        assertEquals(UiState.Success(listOf(slot)), viewModel.uiState.value.availability)
    }

    // Free times

    private val monday9to12 = AvailabilitySlot(DayOfWeek.MONDAY, LocalTime.of(9, 0), LocalTime.of(12, 0))
    private val tuesdayEvening = AvailabilitySlot(DayOfWeek.TUESDAY, LocalTime.of(18, 0), LocalTime.of(20, 0))

    @Test
    fun `free times can be added and removed, and saving sends them all`() = runTest {
        var saved: List<AvailabilitySlot>? = null
        val viewModel = AvailabilityViewModel(
            StubAvailabilityRepository(get = { listOf(monday9to12) }, save = { saved = it; it }),
            SavedStateHandle(),
        )
        assertFalse(viewModel.uiState.value.canSave)

        assertNull(viewModel.addSlot(tuesdayEvening))
        assertEquals(SlotError.OVERLAPS, viewModel.addSlot(monday9to12.copy(start = LocalTime.of(11, 0), end = LocalTime.of(13, 0))))
        viewModel.removeSlot(monday9to12)
        assertTrue(viewModel.uiState.value.hasUnsavedChanges)

        viewModel.save()

        assertEquals(listOf(tuesdayEvening), saved)
        assertTrue(viewModel.uiState.value.saved)
        assertFalse(viewModel.uiState.value.hasUnsavedChanges)
    }

    @Test
    fun `a failed save keeps the edits and shows why`() = runTest {
        val viewModel = AvailabilityViewModel(
            StubAvailabilityRepository(save = { throw AppException.Server("Free times overlap.", 422) }),
            SavedStateHandle(),
        )
        viewModel.addSlot(tuesdayEvening)

        viewModel.save()

        val state = viewModel.uiState.value
        assertEquals(UserMessage.Text("Free times overlap."), state.saveError)
        assertEquals(listOf(tuesdayEvening), state.slots)
        assertFalse(state.saved)
        assertTrue(state.canSave)
    }

    @Test
    fun `unsaved free times survive process death, including removing them all`() = runTest {
        val repository = StubAvailabilityRepository(get = { listOf(monday9to12) })
        val savedState = SavedStateHandle()
        val first = AvailabilityViewModel(repository, savedState)
        first.addSlot(tuesdayEvening)

        assertEquals(listOf(monday9to12, tuesdayEvening), AvailabilityViewModel(repository, savedState).uiState.value.slots)

        val second = AvailabilityViewModel(repository, savedState)
        second.removeSlot(monday9to12)
        second.removeSlot(tuesdayEvening)
        val restored = AvailabilityViewModel(repository, savedState).uiState.value
        assertEquals(emptyList<AvailabilitySlot>(), restored.slots)
        assertTrue(restored.hasUnsavedChanges)
    }

    @Test
    fun `free times can't be edited while they're saved`() = runTest {
        val gate = MutableStateFlow(false)
        val viewModel = AvailabilityViewModel(
            StubAvailabilityRepository(save = { gate.first { it }; it }),
            SavedStateHandle(),
        )
        viewModel.addSlot(tuesdayEvening)
        viewModel.save()
        assertTrue(viewModel.uiState.value.isSaving)

        viewModel.addSlot(monday9to12)
        viewModel.removeSlot(tuesdayEvening)
        assertEquals(listOf(tuesdayEvening), viewModel.uiState.value.slots)

        gate.value = true
        assertTrue(viewModel.uiState.value.saved)
    }
}
