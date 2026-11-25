package com.smartstudent.ai.data.remote.api

import com.smartstudent.ai.data.remote.dto.JobDto
import com.smartstudent.ai.data.remote.dto.StudyPlanDto
import com.smartstudent.ai.data.remote.dto.StudyPlanGenerateRequest
import retrofit2.Response
import retrofit2.http.Body
import retrofit2.http.DELETE
import retrofit2.http.GET
import retrofit2.http.POST
import retrofit2.http.Path

/** Sprint 3 (contract proposal). */
interface StudyPlanApi {
    /**
     * v0.3: starts the planning agents and returns 202 with a job of type
     * [com.smartstudent.ai.data.remote.dto.JobTypes.STUDY_PLAN_GENERATION]. Poll [JobApi.getJob];
     * on success, load the PROPOSED plan with [getPlan] using the job's `result_id`.
     */
    @POST("study-plans/generate")
    suspend fun generate(@Body request: StudyPlanGenerateRequest): JobDto

    /** v0.3: a plan by id; 404 if unknown or not the caller's. */
    @GET("study-plans/{id}")
    suspend fun getPlan(@Path("id") planId: String): StudyPlanDto

    /** v0.5 proposal: the confirmed plan in effect; 404 if the student has none. Suggested plans are only reached by id. */
    @GET("study-plans/current")
    suspend fun getCurrent(): StudyPlanDto

    /** Moves a PROPOSED plan to CONFIRMED; 409 if it is already confirmed. */
    @POST("study-plans/{id}/confirm")
    suspend fun confirm(@Path("id") planId: String): StudyPlanDto

    /**
     * v0.5 proposal: throws away a PROPOSED plan (204); 404 if unknown, 409 if it's confirmed. Returns a [Response]
     * because 204 has no body.
     */
    @DELETE("study-plans/{id}")
    suspend fun discard(@Path("id") planId: String): Response<Unit>
}
