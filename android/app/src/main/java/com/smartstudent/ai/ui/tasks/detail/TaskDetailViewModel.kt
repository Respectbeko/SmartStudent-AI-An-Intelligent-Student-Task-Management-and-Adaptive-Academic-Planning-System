package com.smartstudent.ai.ui.tasks.detail

import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.createSavedStateHandle
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import androidx.navigation.toRoute
import com.smartstudent.ai.data.repository.TaskRepository
import com.smartstudent.ai.di.appContainer
import com.smartstudent.ai.domain.model.Task
import com.smartstudent.ai.ui.common.UiState
import com.smartstudent.ai.ui.navigation.Route
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

/** Read-only detail view for Sprint 1; editing arrives with the Sprint 2 task screens. */
class TaskDetailViewModel(
    private val taskId: String,
    private val repository: TaskRepository,
) : ViewModel() {

    private val _uiState = MutableStateFlow<UiState<Task>>(UiState.Loading)
    val uiState: StateFlow<UiState<Task>> = _uiState.asStateFlow()

    init {
        load()
    }

    fun retry() = load()

    private var loadJob: Job? = null

    private fun load() {
        // Cancel any in-flight load so a slow, stale response can't overwrite a newer one.
        loadJob?.cancel()
        loadJob = viewModelScope.launch {
            _uiState.value = UiState.Loading
            _uiState.value = try {
                repository.getTask(taskId)?.let { UiState.Success(it) } ?: UiState.Empty
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                UiState.Error()
            }
        }
    }

    companion object {
        val Factory: ViewModelProvider.Factory = viewModelFactory {
            initializer {
                val route = createSavedStateHandle().toRoute<Route.TaskDetail>()
                TaskDetailViewModel(route.taskId, appContainer().taskRepository)
            }
        }
    }
}
