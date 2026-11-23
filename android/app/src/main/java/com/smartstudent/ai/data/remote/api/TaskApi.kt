package com.smartstudent.ai.data.remote.api

import com.smartstudent.ai.data.remote.dto.ConfirmProposalsRequest
import com.smartstudent.ai.data.remote.dto.TaskCreateRequest
import com.smartstudent.ai.data.remote.dto.TaskDto
import com.smartstudent.ai.data.remote.dto.TaskExtractRequest
import com.smartstudent.ai.data.remote.dto.TaskExtractResponse
import kotlinx.serialization.json.JsonObject
import retrofit2.Response
import retrofit2.http.Body
import retrofit2.http.DELETE
import retrofit2.http.GET
import retrofit2.http.PATCH
import retrofit2.http.POST
import retrofit2.http.Path
import retrofit2.http.Query

/** Sprint 2. All endpoints require `Authorization: Bearer <token>` and only see the caller's tasks. */
interface TaskApi {
    /**
     * Sorted by `due_at` ascending. Both filters are optional. [status] is a wire value such as
     * "in_progress"; pass `TaskStatusDto.X.wireValue`.
     */
    @GET("tasks")
    suspend fun getTasks(
        @Query("status") status: String? = null,
        @Query("course") course: String? = null,
    ): List<TaskDto>

    @GET("tasks/{id}")
    suspend fun getTask(@Path("id") id: String): TaskDto

    /** Returns 201 with the created task. */
    @POST("tasks")
    suspend fun createTask(@Body request: TaskCreateRequest): TaskDto

    /**
     * Only the fields in [body] change. The body is a JSON object rather than a DTO so it can carry
     * explicit `null`s, which clear `description`, `course` or `due_at` (contract v0.3 proposal).
     * Build it with `patchBody` or `TaskDraft.toPatchBody` (TaskMappers.kt).
     */
    @PATCH("tasks/{id}")
    suspend fun updateTask(@Path("id") id: String, @Body body: JsonObject): TaskDto

    /** Returns 204 No Content. */
    @DELETE("tasks/{id}")
    suspend fun deleteTask(@Path("id") id: String): Response<Unit>

    /**
     * Contract v0.2 proposal (Sprint 4). Asks the AI for tasks found in a ready document or a piece
     * of text. Saves nothing. 404 for an unknown document, 409 if it isn't READY yet.
     */
    @POST("tasks/extract")
    suspend fun extractTasks(@Body request: TaskExtractRequest): TaskExtractResponse

    /**
     * Contract v0.2 proposal. Saves the proposals the student accepted and returns 201 with the
     * created tasks, in request order. 404 for an unknown proposal, 409 if one was already confirmed.
     */
    @POST("tasks/proposals/confirm")
    suspend fun confirmProposals(@Body request: ConfirmProposalsRequest): List<TaskDto>
}
