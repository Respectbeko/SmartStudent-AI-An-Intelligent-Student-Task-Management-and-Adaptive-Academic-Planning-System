package com.smartstudent.ai.data.remote.api

import com.smartstudent.ai.data.remote.dto.AvailabilityDto
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.PUT

/** Sprint 3, contract v0.5 proposal. */
interface AvailabilityApi {
    /** The student's weekly free times; `{"slots": []}` when none are set. */
    @GET("availability")
    suspend fun getAvailability(): AvailabilityDto

    /** Replaces all free times; `422` for an invalid or overlapping slot. */
    @PUT("availability")
    suspend fun saveAvailability(@Body body: AvailabilityDto): AvailabilityDto
}
