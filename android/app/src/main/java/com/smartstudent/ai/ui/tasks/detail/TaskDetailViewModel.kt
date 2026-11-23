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
import com.smartstudent.ai.domain.model.TaskStatus
import com.smartstudent.ai.ui.common.UiState
import com.smartstudent.ai.ui.common.UserMessage
import com.smartstudent.ai.ui.common.toUserMessage
import com.smartstudent.ai.ui.navigation.Route
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.catch
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.flatMapLatest
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.onStart
import kotlinx.coroutines.flow.runningFold
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class TaskDetailUiState(
    val task: UiState<Task> = UiState.Loading,
    /** A status change or delete is in flight; actions are disabled meanwhile. */
    val isWorking: Boolean = false,
    val actionError: UserMessage? = null,
    /** True once the task is deleted; the screen then closes. */
    val deleted: Boolean = false,
)

private data class ActionState(
    val isWorking: Boolean = false,
    val error: UserMessage? = null,
    /** A delete is in flight. The repository may report the task gone before the call returns. */
    val deleting: Boolean = false,
    val deleted: Boolean = false,
)

/** Shows one task and lets the student change its status or delete it. Editing has its own screen. */
class TaskDetailViewModel(
    private val taskId: String,
    private val repository: TaskRepository,
) : ViewModel() {

    private val reloadTrigger = MutableStateFlow(0)
    private val actions = MutableStateFlow(ActionState())

    // flatMapLatest cancels the previous load on retry, so a slow, stale response can't win.
    @OptIn(ExperimentalCoroutinesApi::class)
    private val task = reloadTrigger.flatMapLatest {
        repository.observeTask(taskId)
            .map<Task?, UiState<Task>> { it?.let { task -> UiState.Success(task) } ?: UiState.Empty }
            .onStart { emit(UiState.Loading) }
            .catch { emit(UiState.Error(it.toUserMessage())) }
    }

    val uiState: StateFlow<TaskDetailUiState> = combine(task, actions, ::Pair)
        .runningFold(TaskDetailUiState()) { previous, (task, action) ->
            // During and after a delete the task flow reports "not found". Keep showing the task while the screen closes.
            val keep = (action.deleting || action.deleted) && task !is UiState.Success && previous.task is UiState.Success
            val shown = if (keep) previous.task else task
            TaskDetailUiState(task = shown, isWorking = action.isWorking, actionError = action.error, deleted = action.deleted)
        }
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), TaskDetailUiState())

    fun retry() = reloadTrigger.update { it + 1 }

    fun setStatus(status: TaskStatus) = runAction { repository.setStatus(taskId, status) }

    fun delete() = runAction(deleting = true) {
        repository.deleteTask(taskId)
        actions.update { it.copy(deleted = true) }
    }

    fun dismissActionError() = actions.update { it.copy(error = null) }

    private fun runAction(deleting: Boolean = false, block: suspend () -> Unit) {
        if (actions.value.isWorking || actions.value.deleted) return
        // Set before the repository call, so a "task gone" emission during the call is already covered.
        actions.update { it.copy(isWorking = true, error = null, deleting = deleting) }
        viewModelScope.launch {
            try {
                block()
                actions.update { it.copy(isWorking = false) }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                actions.update { it.copy(isWorking = false, deleting = false, error = e.toUserMessage()) }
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
