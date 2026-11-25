package com.smartstudent.ai.testing

import com.smartstudent.ai.data.repository.TaskRepository
import com.smartstudent.ai.domain.model.ConfirmedProposal
import com.smartstudent.ai.domain.model.Task
import com.smartstudent.ai.domain.model.TaskDraft
import com.smartstudent.ai.domain.model.TaskStatus
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.emptyFlow

/** A [TaskRepository] whose operations are lambdas; anything a test doesn't set fails loudly. */
class StubTaskRepository(
    private val observeAll: () -> Flow<List<Task>> = { emptyFlow() },
    private val refresh: suspend () -> Unit = { unexpected("refreshTasks") },
    private val observeOne: (String) -> Flow<Task?> = { emptyFlow() },
    private val get: suspend (String) -> Task? = { unexpected("getTask") },
    private val create: suspend (TaskDraft) -> Task = { unexpected("createTask") },
    private val update: suspend (String, TaskDraft) -> Task = { _, _ -> unexpected("updateTask") },
    private val status: suspend (String, TaskStatus) -> Task = { _, _ -> unexpected("setStatus") },
    private val delete: suspend (String) -> Unit = { unexpected("deleteTask") },
    private val confirm: suspend (List<ConfirmedProposal>) -> List<Task> = { unexpected("confirmProposals") },
) : TaskRepository {
    override fun observeTasks(): Flow<List<Task>> = observeAll()
    override suspend fun refreshTasks() = refresh()
    override fun observeTask(id: String): Flow<Task?> = observeOne(id)
    override suspend fun getTask(id: String): Task? = get(id)
    override suspend fun createTask(draft: TaskDraft): Task = create(draft)
    override suspend fun updateTask(id: String, draft: TaskDraft): Task = update(id, draft)
    override suspend fun setStatus(id: String, status: TaskStatus): Task = this.status(id, status)
    override suspend fun deleteTask(id: String) = delete(id)
    override suspend fun confirmProposals(proposals: List<ConfirmedProposal>): List<Task> = confirm(proposals)
}

private fun unexpected(name: String): Nothing = throw AssertionError("$name was not expected in this test")
