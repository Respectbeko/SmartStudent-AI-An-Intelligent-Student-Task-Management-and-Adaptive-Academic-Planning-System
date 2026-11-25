package com.smartstudent.ai.ui.plan

import androidx.lifecycle.SavedStateHandle
import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.createSavedStateHandle
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import com.smartstudent.ai.data.AppException
import com.smartstudent.ai.data.repository.StudyPlanRepository
import com.smartstudent.ai.data.repository.TaskRepository
import com.smartstudent.ai.di.appContainer
import com.smartstudent.ai.domain.model.PlanGeneration
import com.smartstudent.ai.domain.model.StudyPlan
import com.smartstudent.ai.domain.model.StudyPlanStatus
import com.smartstudent.ai.domain.model.StudySession
import com.smartstudent.ai.domain.model.Task
import com.smartstudent.ai.domain.model.TaskDeadlineOrder
import com.smartstudent.ai.domain.model.TaskStatus
import com.smartstudent.ai.ui.common.UiState
import com.smartstudent.ai.ui.common.UserMessage
import com.smartstudent.ai.ui.common.mapSuccess
import com.smartstudent.ai.ui.common.toUserMessage
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.catch
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.flatMapLatest
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.onStart
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import java.time.LocalDate

/** One day of a plan: the open tasks due that day and the study sessions on it. */
data class PlanDay(val date: LocalDate, val deadlines: List<Task>, val sessions: List<StudySession>)

/** A plan as the screen shows it, day by day. Days with neither deadlines nor sessions are left out. */
data class PlanView(val plan: StudyPlan, val days: List<PlanDay>)

/** Puts [plan]'s sessions and the deadlines of [tasks] in its period together, day by day. */
fun buildPlanView(plan: StudyPlan, tasks: List<Task>): PlanView {
    val period = plan.period ?: return PlanView(plan, emptyList())
    val deadlines = tasks
        .filter { it.status != TaskStatus.DONE && it.dueAt != null && it.dueAt.toLocalDate() in period }
        .sortedWith(TaskDeadlineOrder)
        .groupBy { it.dueAt!!.toLocalDate() }
    val sessions = plan.sessions.groupBy { it.start.toLocalDate() }
    val days = (deadlines.keys + sessions.keys).toSortedSet().map { date ->
        PlanDay(date, deadlines[date].orEmpty(), sessions[date].orEmpty())
    }
    return PlanView(plan, days)
}

/** A short confirmation shown after an action worked. */
enum class PlanNotice { CONFIRMED, DISCARDED }

/**
 * @property current the student's confirmed plan; Empty when there's none.
 * @property proposal the suggested plan under review, or null when there's none.
 * @property isGenerating the planner is working; the screen shows that instead of the plans.
 * @property message why the last action or generation failed, shown as a snackbar.
 * @property deadlinesUnavailable the tasks couldn't be loaded, so the plan is shown without its deadlines.
 * @property isRefreshing a pull-to-refresh of the confirmed plan is running; the plan stays shown meanwhile.
 */
data class StudyPlanUiState(
    val current: UiState<PlanView> = UiState.Loading,
    val proposal: UiState<PlanView>? = null,
    val isGenerating: Boolean = false,
    val isConfirming: Boolean = false,
    val isDiscarding: Boolean = false,
    val message: UserMessage? = null,
    val notice: PlanNotice? = null,
    val deadlinesUnavailable: Boolean = false,
    val isRefreshing: Boolean = false,
) {
    val isBusy: Boolean get() = isConfirming || isDiscarding
    val canStartNew: Boolean get() = !isGenerating && proposal == null && current !is UiState.Loading
}

private data class Flags(
    val isGenerating: Boolean = false,
    val isConfirming: Boolean = false,
    val isDiscarding: Boolean = false,
    val message: UserMessage? = null,
    val notice: PlanNotice? = null,
    val isRefreshing: Boolean = false,
)

/**
 * The study-plan tab. The planner runs as a backend job: [onGenerationStarted] gets its id from the create screen,
 * and the ViewModel polls it every [pollIntervalMillis] until it's done, for at most [maxPolls] polls (5 minutes,
 * contract v0.4). The job and the suggested plan's id are kept in [savedState], so both survive Android ending the
 * app in the background. A suggested plan changes nothing until [confirm].
 */
class StudyPlanViewModel(
    private val repository: StudyPlanRepository,
    private val taskRepository: TaskRepository,
    private val savedState: SavedStateHandle,
    private val pollIntervalMillis: Long = POLL_INTERVAL_MILLIS,
    private val maxPolls: Int = MAX_POLLS,
) : ViewModel() {

    private val current = MutableStateFlow<UiState<StudyPlan>>(UiState.Loading)
    private val proposal = MutableStateFlow<UiState<StudyPlan>?>(null)
    private val flags = MutableStateFlow(Flags())
    private val tasksReload = MutableStateFlow(0)

    private var currentJob: Job? = null
    private var proposalJob: Job? = null
    private var pollJob: Job? = null

    /** The student's tasks for the deadlines in a plan; null when they couldn't be loaded. */
    @OptIn(ExperimentalCoroutinesApi::class)
    private val tasks: Flow<List<Task>?> = tasksReload.flatMapLatest {
        taskRepository.observeTasks().map<List<Task>, List<Task>?> { it }.onStart { emit(emptyList()) }.catch { emit(null) }
    }

    val uiState: StateFlow<StudyPlanUiState> = combine(current, proposal, flags, tasks) { current, proposal, flags, tasks ->
        StudyPlanUiState(
            current = current.mapSuccess { buildPlanView(it, tasks.orEmpty()) },
            proposal = proposal?.mapSuccess { buildPlanView(it, tasks.orEmpty()) },
            isGenerating = flags.isGenerating,
            isConfirming = flags.isConfirming,
            isDiscarding = flags.isDiscarding,
            message = flags.message,
            notice = flags.notice,
            deadlinesUnavailable = tasks == null,
            isRefreshing = flags.isRefreshing,
        )
    }.stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), StudyPlanUiState())

    init {
        loadCurrent()
        savedState.get<String>(KEY_PROPOSAL)?.let(::loadProposal)
        savedState.get<String>(KEY_JOB)?.let(::poll)
    }

    /** The create screen started the planner as job [jobId]. */
    fun onGenerationStarted(jobId: String) {
        if (savedState.get<String>(KEY_JOB) == jobId) return
        savedState[KEY_JOB] = jobId
        poll(jobId)
    }

    /** Loads again whatever failed: the confirmed plan, the suggested plan or the deadlines. */
    fun retry() {
        if (current.value is UiState.Error) loadCurrent()
        if (proposal.value is UiState.Error) savedState.get<String>(KEY_PROPOSAL)?.let(::loadProposal)
        if (uiState.value.deadlinesUnavailable) tasksReload.update { it + 1 }
    }

    /**
     * Loads the confirmed plan and the deadlines again (pull to refresh), e.g. after a plan was confirmed on another
     * device. The plan that's shown stays until the new one arrives; a failure keeps it and shows a snackbar.
     * Ignored while the planner runs or a suggestion is under review, which doesn't change on the backend.
     */
    fun refresh() {
        if (flags.value.isRefreshing || flags.value.isGenerating || proposal.value != null) return
        flags.update { it.copy(isRefreshing = true, message = null) }
        currentJob?.cancel()
        currentJob = viewModelScope.launch {
            try {
                val plan = repository.getCurrentPlan()
                current.value = plan?.let { UiState.Success(it) } ?: UiState.Empty
                taskRepository.refreshTasks()
                // A failed task flow has ended, so it must be subscribed again to show the deadlines.
                if (uiState.value.deadlinesUnavailable) tasksReload.update { it + 1 }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                flags.update { it.copy(message = e.toUserMessage()) }
            } finally {
                flags.update { it.copy(isRefreshing = false) }
            }
        }
    }

    fun confirm() {
        val plan = (proposal.value as? UiState.Success)?.data ?: return
        if (flags.value.isConfirming || flags.value.isDiscarding) return
        flags.update { it.copy(isConfirming = true, message = null) }
        viewModelScope.launch {
            try {
                val confirmed = repository.confirmPlan(plan.id)
                currentJob?.cancel()
                current.value = UiState.Success(confirmed)
                dropProposal()
                flags.update { it.copy(isConfirming = false, notice = PlanNotice.CONFIRMED) }
            } catch (e: CancellationException) {
                flags.update { it.copy(isConfirming = false) }
                throw e
            } catch (e: Exception) {
                if (e.isGonePlan()) dropProposal()
                flags.update { it.copy(isConfirming = false, message = e.planMessage()) }
            }
        }
    }

    fun discard() {
        val plan = (proposal.value as? UiState.Success)?.data ?: return
        if (flags.value.isConfirming || flags.value.isDiscarding) return
        flags.update { it.copy(isDiscarding = true, message = null) }
        viewModelScope.launch {
            try {
                repository.discardPlan(plan.id)
                dropProposal()
                flags.update { it.copy(isDiscarding = false, notice = PlanNotice.DISCARDED) }
            } catch (e: CancellationException) {
                flags.update { it.copy(isDiscarding = false) }
                throw e
            } catch (e: Exception) {
                flags.update { it.copy(isDiscarding = false, message = e.toUserMessage()) }
            }
        }
    }

    fun dismissMessage() = flags.update { it.copy(message = null) }
    fun dismissNotice() = flags.update { it.copy(notice = null) }

    private fun loadCurrent() {
        currentJob?.cancel()
        currentJob = viewModelScope.launch {
            current.value = UiState.Loading
            current.value = try {
                repository.getCurrentPlan()?.let { UiState.Success(it) } ?: UiState.Empty
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                UiState.Error(e.toUserMessage())
            }
        }
    }

    private fun loadProposal(id: String) {
        proposalJob?.cancel()
        proposalJob = viewModelScope.launch {
            proposal.value = UiState.Loading
            try {
                val plan = repository.getPlan(id)
                if (plan.status == StudyPlanStatus.CONFIRMED) {
                    // Confirmed already (e.g. the confirm went through just before Android ended the app).
                    currentJob?.cancel()
                    current.value = UiState.Success(plan)
                    dropProposal(cancelLoad = false)
                } else {
                    proposal.value = UiState.Success(plan)
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                if (e.isGonePlan()) {
                    dropProposal(cancelLoad = false)
                    flags.update { it.copy(message = UserMessage.PlanExpired) }
                } else {
                    proposal.value = UiState.Error(e.toUserMessage())
                }
            }
        }
    }

    private fun poll(jobId: String) {
        pollJob?.cancel()
        flags.update { it.copy(isGenerating = true, message = null) }
        pollJob = viewModelScope.launch {
            var polls = 0
            var networkFailures = 0
            while (true) {
                delay(pollIntervalMillis)
                polls++
                val generation = try {
                    repository.getGeneration(jobId).also { networkFailures = 0 }
                } catch (e: CancellationException) {
                    throw e
                } catch (e: AppException.Network) {
                    // A short loss of connection shouldn't end the wait; a long one does.
                    if (++networkFailures >= MAX_NETWORK_FAILURES) return@launch finishGeneration(UserMessage.Network)
                    null
                } catch (e: Exception) {
                    // NotFound: the job expired or the backend lost it.
                    return@launch finishGeneration(if (e is AppException.NotFound) UserMessage.PlanFailed else e.toUserMessage())
                }
                when (generation) {
                    is PlanGeneration.Succeeded -> {
                        savedState[KEY_PROPOSAL] = generation.planId
                        finishGeneration(null)
                        loadProposal(generation.planId)
                        return@launch
                    }
                    is PlanGeneration.Failed ->
                        return@launch finishGeneration(generation.message?.let(UserMessage::Text) ?: UserMessage.PlanFailed)
                    PlanGeneration.Running, null ->
                        if (polls >= maxPolls) return@launch finishGeneration(UserMessage.PlanTimedOut)
                }
            }
        }
    }

    private fun finishGeneration(failure: UserMessage?) {
        savedState.remove<String>(KEY_JOB)
        flags.update { it.copy(isGenerating = false, message = failure ?: it.message) }
    }

    /** [cancelLoad] is false when called from the proposal load itself, which must not cancel itself. */
    private fun dropProposal(cancelLoad: Boolean = true) {
        if (cancelLoad) proposalJob?.cancel()
        savedState.remove<String>(KEY_PROPOSAL)
        proposal.value = null
    }

    private fun Exception.isGonePlan() = this is AppException.NotFound || this is AppException.Expired

    private fun Exception.planMessage(): UserMessage = if (isGonePlan()) UserMessage.PlanExpired else toUserMessage()

    companion object {
        const val POLL_INTERVAL_MILLIS = 2_000L

        /** 5 minutes of polls (contract v0.4). */
        const val MAX_POLLS = 150

        /** Polls in a row that may fail for lack of connection before the app stops waiting. */
        const val MAX_NETWORK_FAILURES = 5

        internal const val KEY_JOB = "plan.jobId"
        internal const val KEY_PROPOSAL = "plan.proposalId"

        val Factory: ViewModelProvider.Factory = viewModelFactory {
            initializer {
                val container = appContainer()
                StudyPlanViewModel(container.studyPlanRepository, container.taskRepository, createSavedStateHandle())
            }
        }
    }
}
