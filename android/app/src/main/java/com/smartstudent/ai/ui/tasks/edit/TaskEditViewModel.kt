package com.smartstudent.ai.ui.tasks.edit

import androidx.lifecycle.ViewModel
import androidx.lifecycle.SavedStateHandle
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.createSavedStateHandle
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import androidx.navigation.toRoute
import com.smartstudent.ai.data.repository.TaskRepository
import com.smartstudent.ai.di.appContainer
import com.smartstudent.ai.domain.model.TaskCategory
import com.smartstudent.ai.domain.model.TaskDraft
import com.smartstudent.ai.domain.model.TaskPriority
import com.smartstudent.ai.domain.model.toDraft
import com.smartstudent.ai.domain.model.withDueDate
import com.smartstudent.ai.ui.common.UiState
import com.smartstudent.ai.ui.common.UserMessage
import com.smartstudent.ai.ui.common.toUserMessage
import com.smartstudent.ai.ui.navigation.Route
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import java.time.LocalDate
import java.time.LocalTime

data class TaskEditUiState(
    val isNew: Boolean,
    /** Loading/Error/Empty (not found) while an existing task is fetched; Success once the form can be shown. */
    val form: UiState<Unit>,
    val draft: TaskDraft = TaskDraft(title = ""),
    private val original: TaskDraft = draft,
    /** Set by the first save attempt, so "title required" isn't shown before the student typed anything. */
    private val submitAttempted: Boolean = false,
    val isSaving: Boolean = false,
    val saveError: UserMessage? = null,
    /** True once the task is saved; the screen then closes. */
    val saved: Boolean = false,
) {
    private val validation: TaskFormErrors get() = validateTaskDraft(draft)

    /**
     * Errors to show now: length errors as you type, "required" only after a save attempt. A too-small
     * estimate also waits for the save attempt, so typing "90" doesn't flash an error at "9".
     */
    val errors: TaskFormErrors
        get() {
            val all = validation
            if (submitAttempted) return all
            val estimateTooBig = (draft.estimatedMinutes ?: 0) > TaskFieldLimits.ESTIMATE_MAX_MINUTES
            return all.copy(
                title = all.title.takeIf { it != TitleError.REQUIRED },
                estimateOutOfRange = all.estimateOutOfRange && estimateTooBig,
            )
        }

    val hasUnsavedChanges: Boolean get() = !saved && draft != original

    val canSave: Boolean get() = form is UiState.Success && !isSaving && !saved

    internal fun attemptSubmit(): TaskEditUiState = copy(submitAttempted = true)
    internal val isValid: Boolean get() = !validation.hasErrors
    /** [draft] differs from [original] when unsaved edits were restored after process death. */
    internal fun loaded(original: TaskDraft, draft: TaskDraft = original) =
        copy(form = UiState.Success(Unit), draft = draft, original = original)
}

/**
 * Create (when [taskId] is null) or edit a task. Status changes happen on the detail screen.
 * The draft is kept in [savedState], so unsaved text survives Android ending the app in the background.
 */
class TaskEditViewModel(
    private val taskId: String?,
    private val repository: TaskRepository,
    private val savedState: SavedStateHandle,
) : ViewModel() {

    private val _uiState = MutableStateFlow(
        if (taskId == null) {
            val empty = TaskEditUiState(isNew = true, form = UiState.Success(Unit))
            savedState.restoreDraft()?.let { empty.copy(draft = it) } ?: empty
        } else {
            TaskEditUiState(isNew = false, form = UiState.Loading)
        },
    )
    val uiState: StateFlow<TaskEditUiState> = _uiState.asStateFlow()

    private var loadJob: Job? = null

    init {
        if (taskId != null) load(taskId)
    }

    fun retryLoad() {
        if (taskId != null) load(taskId)
    }

    private fun load(id: String) {
        loadJob?.cancel()
        loadJob = viewModelScope.launch {
            _uiState.update { it.copy(form = UiState.Loading) }
            try {
                val task = repository.getTask(id)
                _uiState.update { state ->
                    if (task == null) {
                        state.copy(form = UiState.Empty)
                    } else {
                        val original = task.toDraft()
                        state.loaded(original = original, draft = savedState.restoreDraft() ?: original)
                    }
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                _uiState.update { it.copy(form = UiState.Error(e.toUserMessage())) }
            }
        }
    }

    fun onTitleChange(value: String) = editDraft { it.copy(title = value.capped()) }
    fun onCourseChange(value: String) = editDraft { it.copy(course = value.capped()) }
    fun onDescriptionChange(value: String) = editDraft { it.copy(description = value.capped()) }
    fun onPriorityChange(value: TaskPriority) = editDraft { it.copy(priority = value) }

    /** The estimate field's text; see [parseEstimateInput]. Empty removes the estimate. */
    fun onEstimatedMinutesChange(text: String) = editDraft { it.copy(estimatedMinutes = parseEstimateInput(text)) }

    /** Null removes the deadline (and its time). */
    fun onDueDateChange(value: LocalDate?) = editDraft { it.withDueDate(value) }

    /** Null makes the deadline date-only. */
    fun onDueTimeChange(value: LocalTime?) = editDraft { it.copy(dueTime = value) }

    fun dismissSaveError() = _uiState.update { it.copy(saveError = null) }

    fun save() {
        val state = _uiState.value
        if (!state.canSave) return
        _uiState.update { it.attemptSubmit() }
        if (!state.isValid) return

        val draft = state.draft
        viewModelScope.launch {
            _uiState.update { it.copy(isSaving = true, saveError = null) }
            try {
                if (taskId == null) repository.createTask(draft) else repository.updateTask(taskId, draft)
                _uiState.update { it.copy(isSaving = false, saved = true) }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                _uiState.update { it.copy(isSaving = false, saveError = e.toUserMessage()) }
            }
        }
    }

    private fun editDraft(change: (TaskDraft) -> TaskDraft) {
        // Fields are locked while saving so the saved task matches what the student sees.
        val before = _uiState.value.draft
        _uiState.update { if (it.isSaving || it.saved || it.form !is UiState.Success) it else it.copy(draft = change(it.draft)) }
        // Only real edits are stored, so an ignored change can't later restore a half-loaded form.
        _uiState.value.draft.takeIf { it != before }?.let(savedState::saveDraft)
    }

    private fun String.capped() = take(TaskFieldLimits.INPUT_HARD_CAP)

    companion object {
        val Factory: ViewModelProvider.Factory = viewModelFactory {
            initializer {
                val savedState = createSavedStateHandle()
                val route = savedState.toRoute<Route.TaskEdit>()
                TaskEditViewModel(route.taskId, appContainer().taskRepository, savedState)
            }
        }
    }
}

// The draft is stored as plain strings, which SavedStateHandle can put in a Bundle.
private const val KEY_TITLE = "draft.title"
private const val KEY_COURSE = "draft.course"
private const val KEY_DESCRIPTION = "draft.description"
private const val KEY_DUE_DATE = "draft.dueDate"
private const val KEY_DUE_TIME = "draft.dueTime"
private const val KEY_PRIORITY = "draft.priority"
private const val KEY_CATEGORY = "draft.category"
private const val KEY_ESTIMATE = "draft.estimatedMinutes"

private fun SavedStateHandle.saveDraft(draft: TaskDraft) {
    this[KEY_TITLE] = draft.title
    this[KEY_COURSE] = draft.course
    this[KEY_DESCRIPTION] = draft.description
    this[KEY_DUE_DATE] = draft.dueDate?.toString()
    this[KEY_DUE_TIME] = draft.dueTime?.toString()
    this[KEY_PRIORITY] = draft.priority.name
    this[KEY_CATEGORY] = draft.category?.name
    this[KEY_ESTIMATE] = draft.estimatedMinutes?.toString()
}

private fun SavedStateHandle.restoreDraft(): TaskDraft? {
    val title = get<String>(KEY_TITLE) ?: return null
    return TaskDraft(
        title = title,
        course = get<String>(KEY_COURSE).orEmpty(),
        description = get<String>(KEY_DESCRIPTION).orEmpty(),
        dueDate = get<String>(KEY_DUE_DATE)?.let(LocalDate::parse),
        dueTime = get<String>(KEY_DUE_TIME)?.let(LocalTime::parse),
        priority = TaskPriority.entries.firstOrNull { it.name == get<String>(KEY_PRIORITY) } ?: TaskPriority.MEDIUM,
        category = TaskCategory.entries.firstOrNull { it.name == get<String>(KEY_CATEGORY) },
        estimatedMinutes = get<String>(KEY_ESTIMATE)?.toIntOrNull(),
    )
}
