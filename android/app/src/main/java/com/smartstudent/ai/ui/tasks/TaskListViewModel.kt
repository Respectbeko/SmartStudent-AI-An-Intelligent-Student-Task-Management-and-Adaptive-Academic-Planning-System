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
import com.smartstudent.ai.ui.common.asListUiState
import com.smartstudent.ai.ui.common.toListUiState
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.flatMapLatest
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.flow.update

enum class TaskFilter {
    ALL, OPEN, DONE;

    fun matches(task: Task): Boolean = when (this) {
        ALL -> true
        OPEN -> task.status != TaskStatus.DONE
        DONE -> task.status == TaskStatus.DONE
    }
}

data class TaskListUiState(
    val filter: TaskFilter = TaskFilter.ALL,
    val tasks: UiState<List<Task>> = UiState.Loading,
)

class TaskListViewModel(repository: TaskRepository) : ViewModel() {

    private val filter = MutableStateFlow(TaskFilter.ALL)
    private val reloadTrigger = MutableStateFlow(0)

    @OptIn(ExperimentalCoroutinesApi::class)
    private val loadedTasks = reloadTrigger.flatMapLatest { repository.observeTasks().asListUiState() }

    val uiState: StateFlow<TaskListUiState> = combine(filter, loadedTasks) { selected, loaded ->
        val visible = when (loaded) {
            is UiState.Success -> loaded.data.filter(selected::matches).sortedWith(TaskDeadlineOrder).toListUiState()
            else -> loaded
        }
        TaskListUiState(filter = selected, tasks = visible)
    }.stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), TaskListUiState())

    fun onFilterSelected(newFilter: TaskFilter) {
        filter.value = newFilter
    }

    fun retry() = reloadTrigger.update { it + 1 }

    companion object {
        val Factory: ViewModelProvider.Factory = viewModelFactory {
            initializer { TaskListViewModel(appContainer().taskRepository) }
        }
    }
}
