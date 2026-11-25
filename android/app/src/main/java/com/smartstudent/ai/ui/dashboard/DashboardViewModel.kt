package com.smartstudent.ai.ui.dashboard

import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import com.smartstudent.ai.data.repository.AuthRepository
import com.smartstudent.ai.data.repository.StudyPlanRepository
import com.smartstudent.ai.data.repository.TaskRepository
import com.smartstudent.ai.di.appContainer
import com.smartstudent.ai.domain.model.StudyPlan
import com.smartstudent.ai.domain.model.StudySession
import com.smartstudent.ai.domain.model.Task
import com.smartstudent.ai.domain.model.TaskStatus
import com.smartstudent.ai.ui.common.UiState
import com.smartstudent.ai.ui.common.UserMessage
import com.smartstudent.ai.ui.common.asListUiState
import com.smartstudent.ai.ui.common.mapSuccess
import com.smartstudent.ai.ui.common.toUserMessage
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.flatMapLatest
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import java.time.Clock
import java.time.LocalDateTime

data class DashboardSummary(
    val dueToday: Int,
    val overdue: Int,
    val completed: Int,
    val upcoming: List<Task>,
)

class DashboardViewModel(
    repository: TaskRepository,
    private val authRepository: AuthRepository,
    private val studyPlanRepository: StudyPlanRepository,
    private val clock: Clock = Clock.systemDefaultZone(),
) : ViewModel() {

    private val reloadTrigger = MutableStateFlow(0)

    @OptIn(ExperimentalCoroutinesApi::class)
    val uiState: StateFlow<UiState<DashboardSummary>> = reloadTrigger
        .flatMapLatest {
            repository.observeTasks()
                .asListUiState()
                .map { state -> state.mapSuccess { summarize(it, LocalDateTime.now(clock)) } }
        }
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), UiState.Loading)

    private val _signOutError = MutableStateFlow<UserMessage?>(null)

    /** Signing out only fails if the device can't write its storage; shown as a snackbar. */
    val signOutError: StateFlow<UserMessage?> = _signOutError.asStateFlow()

    private val _todayPlan = MutableStateFlow<UiState<List<StudySession>>>(UiState.Loading)
    private var todayPlanJob: Job? = null

    /**
     * The study sessions of the confirmed plan still ahead today. Empty means there's no confirmed plan;
     * a Success with no sessions means the plan has nothing more today.
     */
    val todayPlan: StateFlow<UiState<List<StudySession>>> = _todayPlan.asStateFlow()

    fun retry() = reloadTrigger.update { it + 1 }

    /**
     * Loads today's sessions. The dashboard calls it each time it's shown, so a plan confirmed on the Plan tab
     * shows on return; the sessions shown stay until the new ones arrive.
     */
    fun loadTodayPlan() {
        todayPlanJob?.cancel()
        todayPlanJob = viewModelScope.launch {
            _todayPlan.value = try {
                studyPlanRepository.getCurrentPlan()
                    ?.let { UiState.Success(sessionsLeftToday(it, LocalDateTime.now(clock))) }
                    ?: UiState.Empty
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                UiState.Error(e.toUserMessage())
            }
        }
    }

    /** The app shell switches to the sign-in screen once the session is gone. */
    fun signOut() {
        viewModelScope.launch {
            try {
                authRepository.signOut()
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                _signOutError.value = e.toUserMessage()
            }
        }
    }

    fun dismissSignOutError() {
        _signOutError.value = null
    }

    companion object {
        val Factory: ViewModelProvider.Factory = viewModelFactory {
            initializer {
                val container = appContainer()
                DashboardViewModel(container.taskRepository, container.authRepository, container.studyPlanRepository)
            }
        }
    }
}

internal fun summarize(tasks: List<Task>, now: LocalDateTime, upcomingLimit: Int = 3): DashboardSummary {
    val open = tasks.filter { it.status != TaskStatus.DONE }
    // Tasks without a deadline are never overdue, due today or upcoming. Date-only tasks are due at 23:59.
    val withDeadline = open.mapNotNull { task -> task.dueAt?.let { task to it } }
    val (overdue, notYetDue) = withDeadline.partition { (_, dueAt) -> dueAt.isBefore(now) }
    return DashboardSummary(
        dueToday = notYetDue.count { (_, dueAt) -> dueAt.toLocalDate() == now.toLocalDate() },
        overdue = overdue.size,
        completed = tasks.size - open.size,
        upcoming = notYetDue.sortedBy { (_, dueAt) -> dueAt }.map { (task, _) -> task }.take(upcomingLimit),
    )
}

/** [plan]'s sessions on [now]'s day that haven't ended yet, earliest first, at most [limit]. */
internal fun sessionsLeftToday(plan: StudyPlan, now: LocalDateTime, limit: Int = 3): List<StudySession> =
    plan.sessions
        .filter { it.start.toLocalDate() == now.toLocalDate() && it.end.isAfter(now) }
        .sortedBy { it.start }
        .take(limit)
