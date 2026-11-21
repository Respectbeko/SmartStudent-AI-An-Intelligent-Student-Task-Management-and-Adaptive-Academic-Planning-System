package com.smartstudent.ai.data.remote.api

import com.smartstudent.ai.data.remote.dto.JobDto
import retrofit2.http.GET
import retrofit2.http.Path

/** Contract v0.3 proposal. Poll every few seconds until SUCCEEDED or FAILED; 404 for an unknown or expired job. */
interface JobApi {
    @GET("jobs/{id}")
    suspend fun getJob(@Path("id") id: String): JobDto
}
