package com.smartstudent.ai.data.repository

import com.smartstudent.ai.domain.model.Task
import kotlinx.coroutines.flow.Flow

/** Single source of task data for ViewModels. Implementations may throw on network failure. */
interface TaskRepository {
    fun observeTasks(): Flow<List<Task>>

    /** Returns null when no task with [id] exists. */
    suspend fun getTask(id: String): Task?
}
