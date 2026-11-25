package com.smartstudent.ai.ui.plan.create

import androidx.lifecycle.SavedStateHandle
import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.createSavedStateHandle
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import com.smartstudent.ai.data.repository.AvailabilityRepository
import com.smartstudent.ai.data.repository.StudyPlanRepository
import com.smartstudent.ai.data.repository.TaskRepository
import com.smartstudent.ai.di.appContainer
import com.smartstudent.ai.domain.model.AvailabilitySlot
import com.smartstudent.ai.domain.model.StudyPlanRequest
import com.smartstudent.ai.domain.model.Task
import com.smartstudent.ai.domain.model.TaskDeadlineOrder
import com.smartstudent.ai.domain.model.TaskStatus
import com.smartstudent.ai.ui.common.UiState
import com.smartstudent.ai.ui.common.UserMessage
import com.smartstudent.ai.ui.common.asListUiState
import com.smartstudent.ai.ui.common.toListUiState
import com.smartstudent.ai.ui.common.toUserMessage
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.flatMapLatest
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import java.time.LocalDate

/** The daily study time choices, in minutes; null means no daily limit. */
val DAILY_MINUTES_CHOICES: List<Int?> = listOf(null, 60, 120, 180, 240)

/** The form's values, kept in SavedStateHandle. */
data class StudyPlanForm(
    val startDate: LocalDate,
    val endDate: LocalDate,
    val dailyMinutes: Int? = DEFAULT_DAILY_MINUTES,
    val allTasks: Boolean = true,
    val selectedTaskIds: Set<String> = emptySet(),
) {
    fun toRequest(): StudyPlanRequest = StudyPlanRequest(
        startDate = startDate,
        endDate = endDate,
        dailyStudyMinutes = dailyMinutes,
        taskIds = if (allTasks) null else selectedTaskIds.sorted(),
    )

    companion object {
        const val DEFAULT_DAILY_MINUTES = 120

        /** Today and the six days after it. */
        fun default(today: LocalDate) = StudyPlanForm(startDate = today, endDate = today.plusDays(6))
    }
}

/**
 * @property tasks the open tasks the student can pick from.
 * @property availability the weekly free times, for the hint under the form; Empty when none are set.
 * @property startedJobId set once the planner has started; the screen then closes and hands it to the plan tab.
 */
data class StudyPlanCreateUiState(
    val today: LocalDate,
    val form: StudyPlanForm = StudyPlanForm.default(today),
    val tasks: UiState<List<Task>> = UiState.Loading,
    val availability: UiState<List<AvailabilitySlot>> = UiState.Loading,
    private val submitAttempted: Boolean = false,
    val isStarting: Boolean = false,
    val startError: UserMessage? = null,
    val startedJobId: String? = null,
) {
    private val validation: StudyPlanFormErrors
        get() = validatePlanForm(form.startDate, form.endDate, form.allTasks, form.selectedTaskIds.size, today)

    /** Period errors show at once; "choose a task" only after the first attempt. */
    val errors: StudyPlanFormErrors
        get() {
            val all = validation
            return if (submitAttempted || all.tasks != PlanTasksError.NONE_SELECTED) all else all.copy(tasks = null)
        }

    val canStart: Boolean get() = !isStarting && startedJobId == null
}

private data class FormState(
    val form: StudyPlanForm,
    val submitAttempted: Boolean = false,
    val isStarting: Boolean = false,
    val startError: UserMessage? = null,
    val startedJobId: String? = null,
)

/** The "new study plan" form. Starting the planner returns a job id, which the plan tab then polls. */
class StudyPlanCreateViewModel(
    private val today: LocalDate,
    private val taskRepository: TaskRepository,
    private val planRepository: StudyPlanRepository,
    private val availabilityRepository: AvailabilityRepository,
    private val savedState: SavedStateHandle,
) : ViewModel() {

    private val formState = MutableStateFlow(
        FormState(form = savedState.restoreForm() ?: StudyPlanForm.default(today), startedJobId = savedState[KEY_STARTED]),
    )
    private val availability = MutableStateFlow<UiState<List<AvailabilitySlot>>>(UiState.Loading)
    private val tasksReload = MutableStateFlow(0)
    private var availabilityJob: Job? = null

    @OptIn(ExperimentalCoroutinesApi::class)
    private val openTasks = tasksReload.flatMapLatest {
        taskRepository.observeTasks()
            .map { tasks -> tasks.filter { it.status != TaskStatus.DONE }.sortedWith(TaskDeadlineOrder) }
            .asListUiState()
    }

    val uiState: StateFlow<StudyPlanCreateUiState> = combine(formState, openTasks, availability) { state, tasks, slots ->
        StudyPlanCreateUiState(
            today = today,
            form = state.form,
            tasks = tasks,
            availability = slots,
            submitAttempted = state.submitAttempted,
            isStarting = state.isStarting,
            startError = state.startError,
            startedJobId = state.startedJobId,
        )
    }.stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), StudyPlanCreateUiState(today = today, form = formState.value.form))

    fun onStartDateChange(date: LocalDate) = edit { form ->
        // Moving the start keeps the period's length, so a week stays a week.
        val length = (form.endDate.toEpochDay() - form.startDate.toEpochDay()).coerceAtLeast(0)
        form.copy(startDate = date, endDate = date.plusDays(length))
    }

    fun onEndDateChange(date: LocalDate) = edit { it.copy(endDate = date) }
    fun onDailyMinutesChange(minutes: Int?) = edit { it.copy(dailyMinutes = minutes) }
    fun onAllTasksChange(all: Boolean) = edit { it.copy(allTasks = all) }

    fun onTaskToggle(taskId: String) = edit { form ->
        val selected = form.selectedTaskIds
        form.copy(selectedTaskIds = if (taskId in selected) selected - taskId else selected + taskId)
    }

    fun retryTasks() = tasksReload.update { it + 1 }

    /** Loads the free times; the screen calls it whenever it's shown, so edits made on the free-times screen show. */
    fun loadAvailability() {
        availabilityJob?.cancel()
        availabilityJob = viewModelScope.launch {
            if (availability.value !is UiState.Success) availability.value = UiState.Loading
            availability.value = try {
                availabilityRepository.getAvailability().toListUiState()
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                UiState.Error(e.toUserMessage())
            }
        }
    }

    fun dismissStartError() = formState.update { it.copy(startError = null) }

    fun start() {
        val state = formState.value
        if (state.isStarting || state.startedJobId != null) return
        formState.update { it.copy(submitAttempted = true) }
        if (validatePlanForm(state.form.startDate, state.form.endDate, state.form.allTasks, state.form.selectedTaskIds.size, today).hasErrors) {
            return
        }
        // Tasks that are no longer open (done or deleted meanwhile) aren't sent.
        val open = (uiState.value.tasks as? UiState.Success)?.data?.map { it.id }?.toSet()
        val form = if (open == null) state.form else state.form.copy(selectedTaskIds = state.form.selectedTaskIds intersect open)
        if (!form.allTasks && form.selectedTaskIds.isEmpty()) return edit { form }
        viewModelScope.launch {
            formState.update { it.copy(isStarting = true, startError = null) }
            try {
                val jobId = planRepository.startGeneration(form.toRequest())
                savedState[KEY_STARTED] = jobId
                formState.update { it.copy(isStarting = false, startedJobId = jobId) }
            } catch (e: CancellationException) {
                formState.update { it.copy(isStarting = false) }
                throw e
            } catch (e: Exception) {
                formState.update { it.copy(isStarting = false, startError = e.toUserMessage()) }
            }
        }
    }

    private fun edit(change: (StudyPlanForm) -> StudyPlanForm) {
        val state = formState.value
        if (state.isStarting || state.startedJobId != null) return
        val form = change(state.form)
        formState.update { it.copy(form = form) }
        savedState.saveForm(form)
    }

    companion object {
        internal const val KEY_STARTED = "planForm.startedJob"

        val Factory: ViewModelProvider.Factory = viewModelFactory {
            initializer {
                val container = appContainer()
                StudyPlanCreateViewModel(
                    today = LocalDate.now(),
                    taskRepository = container.taskRepository,
                    planRepository = container.studyPlanRepository,
                    availabilityRepository = container.availabilityRepository,
                    savedState = createSavedStateHandle(),
                )
            }
        }
    }
}

private const val KEY_START = "planForm.start"
private const val KEY_END = "planForm.end"
private const val KEY_MINUTES = "planForm.minutes"
private const val KEY_ALL = "planForm.allTasks"
private const val KEY_SELECTED = "planForm.selected"

/** "No limit" is stored as 0, because SavedStateHandle can't tell a stored null from a missing value. */
private fun SavedStateHandle.saveForm(form: StudyPlanForm) {
    this[KEY_START] = form.startDate.toString()
    this[KEY_END] = form.endDate.toString()
    this[KEY_MINUTES] = form.dailyMinutes ?: 0
    this[KEY_ALL] = form.allTasks
    this[KEY_SELECTED] = ArrayList(form.selectedTaskIds)
}

private fun SavedStateHandle.restoreForm(): StudyPlanForm? {
    val start = get<String>(KEY_START)?.let(LocalDate::parse) ?: return null
    return StudyPlanForm(
        startDate = start,
        endDate = get<String>(KEY_END)?.let(LocalDate::parse) ?: start.plusDays(6),
        dailyMinutes = get<Int>(KEY_MINUTES)?.takeIf { it > 0 },
        allTasks = get<Boolean>(KEY_ALL) ?: true,
        selectedTaskIds = get<ArrayList<String>>(KEY_SELECTED)?.toSet().orEmpty(),
    )
}
