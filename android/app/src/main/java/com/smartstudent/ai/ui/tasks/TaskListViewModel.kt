package com.smartstudent.ai.ui.tasks

import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import com.smartstudent.ai.data.repository.TaskRepository
import com.smartstudent.ai.di.appContainer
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
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.flatMapLatest
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

enum class TaskFilter {
    ALL, OPEN, DONE;

    fun matches(task: Task): Boolean = when (this) {
        ALL -> true
        OPEN -> task.status != TaskStatus.DONE
        DONE -> task.status == TaskStatus.DONE
    }
}

/**
 * @property isRefreshing a pull-to-refresh is running; the list stays shown meanwhile.
 * @property refreshError why the last refresh failed, shown as a snackbar over the list that's still shown.
 */
data class TaskListUiState(
    val filter: TaskFilter = TaskFilter.ALL,
    val tasks: UiState<List<Task>> = UiState.Loading,
    val isRefreshing: Boolean = false,
    val refreshError: UserMessage? = null,
)

private data class RefreshState(val isRefreshing: Boolean = false, val error: UserMessage? = null)

class TaskListViewModel(private val repository: TaskRepository) : ViewModel() {

    private val filter = MutableStateFlow(TaskFilter.ALL)
    private val reloadTrigger = MutableStateFlow(0)
    private val refresh = MutableStateFlow(RefreshState())

    @OptIn(ExperimentalCoroutinesApi::class)
    private val loadedTasks = reloadTrigger.flatMapLatest { repository.observeTasks().asListUiState() }

    val uiState: StateFlow<TaskListUiState> = combine(filter, loadedTasks, refresh) { selected, loaded, refreshing ->
        val visible = when (loaded) {
            is UiState.Success -> loaded.data.filter(selected::matches).sortedWith(TaskDeadlineOrder).toListUiState()
            else -> loaded
        }
        TaskListUiState(filter = selected, tasks = visible, isRefreshing = refreshing.isRefreshing, refreshError = refreshing.error)
    }.stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), TaskListUiState())

    fun onFilterSelected(newFilter: TaskFilter) {
        filter.value = newFilter
    }

    fun retry() = reloadTrigger.update { it + 1 }

    /**
     * Loads the list again (pull to refresh). Ignored while a refresh is running. A failure keeps the list
     * that's shown and reports [TaskListUiState.refreshError].
     */
    fun refresh() {
        if (refresh.value.isRefreshing) return
        refresh.value = RefreshState(isRefreshing = true)
        viewModelScope.launch {
            try {
                repository.refreshTasks()
                refresh.value = RefreshState()
            } catch (e: CancellationException) {
                refresh.value = RefreshState()
                throw e
            } catch (e: Exception) {
                refresh.value = RefreshState(error = e.toUserMessage())
            }
        }
    }

    fun dismissRefreshError() = refresh.update { it.copy(error = null) }

    companion object {
        val Factory: ViewModelProvider.Factory = viewModelFactory {
            initializer { TaskListViewModel(appContainer().taskRepository) }
        }
    }
}
