package com.smartstudent.ai.data.remote.api

import com.smartstudent.ai.data.remote.dto.StudyPlanDto
import com.smartstudent.ai.data.remote.dto.StudyPlanGenerateRequest
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.POST
import retrofit2.http.Path

/** Sprint 3 (contract proposal). */
interface StudyPlanApi {
    /** Runs the planning agents synchronously and returns a PROPOSED plan. May take tens of seconds. */
    @POST("study-plans/generate")
    suspend fun generate(@Body request: StudyPlanGenerateRequest): StudyPlanDto

    /** The latest confirmed or proposed plan; 404 if the user has none. */
    @GET("study-plans/current")
    suspend fun getCurrent(): StudyPlanDto

    /** Moves a PROPOSED plan to CONFIRMED; 409 if it is already confirmed. */
    @POST("study-plans/{id}/confirm")
    suspend fun confirm(@Path("id") planId: String): StudyPlanDto
}
