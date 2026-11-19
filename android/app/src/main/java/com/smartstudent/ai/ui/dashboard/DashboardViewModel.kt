package com.smartstudent.ai.ui.dashboard

import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import com.smartstudent.ai.data.repository.TaskRepository
import com.smartstudent.ai.di.appContainer
import com.smartstudent.ai.domain.model.Task
import com.smartstudent.ai.domain.model.TaskStatus
import com.smartstudent.ai.ui.common.UiState
import com.smartstudent.ai.ui.common.asListUiState
import com.smartstudent.ai.ui.common.mapSuccess
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.flatMapLatest
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.flow.update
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

    fun retry() = reloadTrigger.update { it + 1 }

    companion object {
        val Factory: ViewModelProvider.Factory = viewModelFactory {
            initializer { DashboardViewModel(appContainer().taskRepository) }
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
