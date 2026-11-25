package com.smartstudent.ai.data.repository

import com.smartstudent.ai.domain.model.ConfirmedProposal
import com.smartstudent.ai.domain.model.Task
import com.smartstudent.ai.domain.model.TaskDraft
import com.smartstudent.ai.domain.model.TaskStatus
import kotlinx.coroutines.flow.Flow

/**
 * Single source of task data for ViewModels. Implementations may throw on failure, preferably
 * [com.smartstudent.ai.data.AppException]. Observed flows reflect successful writes.
 */
interface TaskRepository {
    fun observeTasks(): Flow<List<Task>>

    /**
     * Loads the task list from its source again, even if it was loaded moments ago, e.g. when the student pulls
     * to refresh. Observed flows then show the result. On failure it throws and the observed data stays as it was.
     */
    suspend fun refreshTasks()

    /** Emits null when no task with [id] exists (or it was deleted). */
    fun observeTask(id: String): Flow<Task?>

    /** Returns null when no task with [id] exists. */
    suspend fun getTask(id: String): Task?

    /** Creates a task with status TODO and returns it. */
    suspend fun createTask(draft: TaskDraft): Task

    /** Replaces the editable fields of task [id] with [draft]. Throws NotFound if it doesn't exist. */
    suspend fun updateTask(id: String, draft: TaskDraft): Task

    suspend fun setStatus(id: String, status: TaskStatus): Task

    /** Deletes task [id]. A task that's already gone counts as deleted, so a repeated or retried delete succeeds. */
    suspend fun deleteTask(id: String)

    /**
     * Saves the accepted AI proposals as tasks and returns them in request order. All or nothing:
     * if one proposal is unknown, already confirmed or expired ([com.smartstudent.ai.data.AppException.Expired]),
     * no task is saved. Proposals left out are discarded by the backend.
     */
    suspend fun confirmProposals(proposals: List<ConfirmedProposal>): List<Task>
}
