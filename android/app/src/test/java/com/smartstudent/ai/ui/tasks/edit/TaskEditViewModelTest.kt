package com.smartstudent.ai.ui.tasks.edit

import androidx.lifecycle.SavedStateHandle
import com.smartstudent.ai.data.AppException
import com.smartstudent.ai.data.repository.TaskRepository
import com.smartstudent.ai.data.repository.sampleTasks
import com.smartstudent.ai.domain.model.Task
import com.smartstudent.ai.domain.model.TaskCategory
import com.smartstudent.ai.domain.model.TaskDraft
import com.smartstudent.ai.domain.model.TaskPriority
import com.smartstudent.ai.domain.model.toDraft
import com.smartstudent.ai.testing.MainDispatcherRule
import com.smartstudent.ai.testing.StubTaskRepository
import com.smartstudent.ai.ui.common.UiState
import com.smartstudent.ai.ui.common.UserMessage
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import java.time.LocalDate
import java.time.LocalTime

/** Most tests don't care about process death; they get a fresh saved state. */
private fun TaskEditViewModel(taskId: String?, repository: TaskRepository) = TaskEditViewModel(taskId, repository, SavedStateHandle())

class TaskEditViewModelTest {

    @get:Rule
    val mainDispatcherRule = MainDispatcherRule()

    private val tasks = sampleTasks(LocalDate.of(2026, 1, 15))

    @Test
    fun `new task form is ready and shows no errors before the first save`() {
        val viewModel = TaskEditViewModel(null, StubTaskRepository())

        val state = viewModel.uiState.value
        assertTrue(state.isNew)
        assertEquals(UiState.Success(Unit), state.form)
        assertNull(state.errors.title)
        assertFalse(state.hasUnsavedChanges)
    }

    @Test
    fun `saving without a title shows the error and saves nothing`() {
        val viewModel = TaskEditViewModel(null, StubTaskRepository()) // create() would throw

        viewModel.save()

        val state = viewModel.uiState.value
        assertEquals(TitleError.REQUIRED, state.errors.title)
        assertFalse(state.saved)
    }

    @Test
    fun `valid new task is created with the entered draft`() = runTest {
        var saved: TaskDraft? = null
        val viewModel = TaskEditViewModel(null, StubTaskRepository(create = { saved = it; tasks[0] }))

        viewModel.onTitleChange("Lab report")
        viewModel.onCourseChange("PHYS 102")
        viewModel.onPriorityChange(TaskPriority.HIGH)
        viewModel.onDueDateChange(LocalDate.of(2026, 1, 20))
        viewModel.onDueTimeChange(LocalTime.of(17, 0))
        assertTrue(viewModel.uiState.value.hasUnsavedChanges)
        viewModel.save()

        assertEquals(
            TaskDraft(
                title = "Lab report",
                course = "PHYS 102",
                dueDate = LocalDate.of(2026, 1, 20),
                dueTime = LocalTime.of(17, 0),
                priority = TaskPriority.HIGH,
            ),
            saved,
        )
        assertTrue(viewModel.uiState.value.saved)
        assertFalse(viewModel.uiState.value.hasUnsavedChanges)
    }

    @Test
    fun `removing the date also removes the time`() {
        val viewModel = TaskEditViewModel(null, StubTaskRepository())
        viewModel.onDueDateChange(LocalDate.of(2026, 1, 20))
        viewModel.onDueTimeChange(LocalTime.NOON)

        viewModel.onDueDateChange(null)

        assertNull(viewModel.uiState.value.draft.dueTime)
    }

    @Test
    fun `save failure keeps the form and shows the backend message`() = runTest {
        val viewModel = TaskEditViewModel(
            null,
            StubTaskRepository(create = { throw AppException.Server("Title already used") }),
        )
        viewModel.onTitleChange("Essay")

        viewModel.save()

        val state = viewModel.uiState.value
        assertEquals(UserMessage.Text("Title already used"), state.saveError)
        assertFalse(state.isSaving)
        assertFalse(state.saved)
        assertEquals("Essay", state.draft.title)

        viewModel.dismissSaveError()
        assertNull(viewModel.uiState.value.saveError)
    }

    @Test
    fun `fields are locked and save ignored while saving`() = runTest {
        val pending = CompletableDeferred<Unit>()
        var calls = 0
        val viewModel = TaskEditViewModel(
            null,
            StubTaskRepository(create = { calls++; pending.await(); tasks[0] }),
        )
        viewModel.onTitleChange("Essay")

        viewModel.save()
        viewModel.save()
        viewModel.onTitleChange("Changed while saving")

        assertTrue(viewModel.uiState.value.isSaving)
        assertEquals("Essay", viewModel.uiState.value.draft.title)
        assertEquals(1, calls)

        pending.complete(Unit)
        assertTrue(viewModel.uiState.value.saved)
    }

    @Test
    fun `editing loads the task and saves through update`() = runTest {
        var updated: Pair<String, TaskDraft>? = null
        val viewModel = TaskEditViewModel(
            "2",
            StubTaskRepository(
                get = { id -> tasks.first { it.id == id } },
                update = { id, draft -> updated = id to draft; tasks[1] },
            ),
        )

        val loaded = viewModel.uiState.value
        assertFalse(loaded.isNew)
        assertEquals(tasks[1].toDraft(), loaded.draft)
        assertFalse(loaded.hasUnsavedChanges)

        viewModel.onTitleChange("Read chapter 8")
        viewModel.save()

        assertEquals("2" to tasks[1].toDraft().copy(title = "Read chapter 8"), updated)
        assertTrue(viewModel.uiState.value.saved)
    }

    @Test
    fun `missing task gives Empty and cannot be saved`() {
        val viewModel = TaskEditViewModel("nope", StubTaskRepository(get = { null }))

        assertEquals(UiState.Empty, viewModel.uiState.value.form)
        assertFalse(viewModel.uiState.value.canSave)
    }

    @Test
    fun `load failure gives Error, retry recovers`() {
        var fail = true
        val viewModel = TaskEditViewModel(
            "1",
            StubTaskRepository(get = { if (fail) throw AppException.Network() else tasks[0] }),
        )
        assertEquals(UiState.Error(UserMessage.Network), viewModel.uiState.value.form)

        fail = false
        viewModel.retryLoad()

        assertEquals(UiState.Success(Unit), viewModel.uiState.value.form)
        assertEquals(tasks[0].title, viewModel.uiState.value.draft.title)
    }

    @Test
    fun `unsaved new-task text survives process death`() {
        val savedState = SavedStateHandle()
        TaskEditViewModel(null, StubTaskRepository(), savedState).apply {
            onTitleChange("Lab report")
            onCourseChange("PHYS 102")
            onDueDateChange(LocalDate.of(2026, 1, 20))
            onDueTimeChange(LocalTime.of(9, 30))
            onPriorityChange(TaskPriority.HIGH)
        }

        // A new ViewModel with the same saved state is what Android creates after process death.
        val restored = TaskEditViewModel(null, StubTaskRepository(), savedState).uiState.value

        assertEquals(
            TaskDraft("Lab report", "PHYS 102", "", LocalDate.of(2026, 1, 20), LocalTime.of(9, 30), TaskPriority.HIGH),
            restored.draft,
        )
        assertTrue(restored.hasUnsavedChanges)
    }

    @Test
    fun `unsaved edits to an existing task survive process death`() {
        val savedState = SavedStateHandle()
        val repository = StubTaskRepository(get = { tasks[1] })
        TaskEditViewModel("2", repository, savedState).onTitleChange("Read chapter 8")

        val restored = TaskEditViewModel("2", repository, savedState).uiState.value

        assertEquals("Read chapter 8", restored.draft.title)
        assertEquals(tasks[1].course, restored.draft.course)
        assertTrue(restored.hasUnsavedChanges) // still compared with the task as loaded
    }

    @Test
    fun `the category survives process death, so a restored form isn't dirty and saves it`() = runTest {
        val savedState = SavedStateHandle()
        val exam = tasks[1].copy(category = TaskCategory.EXAM)
        var saved: TaskDraft? = null
        val repository = StubTaskRepository(get = { exam }, update = { _, draft -> saved = draft; exam })
        TaskEditViewModel("2", repository, savedState).onTitleChange(exam.title + "!")
        TaskEditViewModel("2", repository, savedState).onTitleChange(exam.title) // back to the loaded value

        val restored = TaskEditViewModel("2", repository, savedState)

        assertEquals(TaskCategory.EXAM, restored.uiState.value.draft.category)
        assertFalse(restored.uiState.value.hasUnsavedChanges)
        restored.onTitleChange(exam.title + " (resit)")
        restored.save()
        assertEquals(TaskCategory.EXAM, saved?.category)
    }

    @Test
    fun `typing stops at the hard cap but the too-long error still shows`() {
        val viewModel = TaskEditViewModel(null, StubTaskRepository())

        viewModel.onDescriptionChange("x".repeat(TaskFieldLimits.INPUT_HARD_CAP + 500))

        val state = viewModel.uiState.value
        assertEquals(TaskFieldLimits.INPUT_HARD_CAP, state.draft.description.length)
        assertTrue(state.errors.descriptionTooLong)
    }

    @Test
    fun `edits ignored while the task is loading are not stored for a restore`() = runTest {
        val savedState = SavedStateHandle()
        val pending = CompletableDeferred<Task?>()
        TaskEditViewModel("2", StubTaskRepository(get = { pending.await() }), savedState).onTitleChange("too early")

        assertTrue(savedState.keys().isEmpty())

        val restored = TaskEditViewModel("2", StubTaskRepository(get = { tasks[1] }), savedState).uiState.value
        assertEquals(tasks[1].toDraft(), restored.draft)
        assertFalse(restored.hasUnsavedChanges)
    }

    @Test
    fun `the estimate is saved with the task`() = runTest {
        var saved: TaskDraft? = null
        val viewModel = TaskEditViewModel(null, StubTaskRepository(create = { saved = it; tasks[0] }))

        viewModel.onTitleChange("Essay")
        viewModel.onEstimatedMinutesChange("90")
        viewModel.save()

        assertEquals(90, saved?.estimatedMinutes)
    }

    @Test
    fun `a too-small estimate shows its error only after a save attempt, a too-big one at once`() {
        val viewModel = TaskEditViewModel(null, StubTaskRepository()) // create() would throw
        viewModel.onTitleChange("Essay")

        viewModel.onEstimatedMinutesChange("9")
        assertFalse(viewModel.uiState.value.errors.estimateOutOfRange)
        viewModel.save()
        assertTrue(viewModel.uiState.value.errors.estimateOutOfRange)
        assertFalse(viewModel.uiState.value.saved)

        val fresh = TaskEditViewModel(null, StubTaskRepository())
        fresh.onEstimatedMinutesChange("1500")
        assertTrue(fresh.uiState.value.errors.estimateOutOfRange)
    }

    @Test
    fun `editing loads the estimate, and emptying the field removes it`() = runTest {
        val estimated = tasks[1].copy(estimatedMinutes = 120)
        var saved: TaskDraft? = TaskDraft(title = "not saved")
        val viewModel = TaskEditViewModel("2", StubTaskRepository(get = { estimated }, update = { _, draft -> saved = draft; estimated }))

        assertEquals(120, viewModel.uiState.value.draft.estimatedMinutes)
        viewModel.onEstimatedMinutesChange("")
        viewModel.save()

        assertNull(saved?.estimatedMinutes)
    }

    @Test
    fun `the estimate survives process death`() {
        val savedState = SavedStateHandle()
        TaskEditViewModel(null, StubTaskRepository(), savedState).apply {
            onTitleChange("Essay")
            onEstimatedMinutesChange("45")
        }

        assertEquals(45, TaskEditViewModel(null, StubTaskRepository(), savedState).uiState.value.draft.estimatedMinutes)
    }
}
