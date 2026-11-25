package com.smartstudent.ai.data.repository

import com.smartstudent.ai.data.AppException
import com.smartstudent.ai.data.remote.NetworkModule
import com.smartstudent.ai.data.remote.api.AvailabilityApi
import com.smartstudent.ai.data.remote.api.JobApi
import com.smartstudent.ai.data.remote.api.StudyPlanApi
import com.smartstudent.ai.data.remote.apiCall
import com.smartstudent.ai.data.remote.toAvailabilityDto
import com.smartstudent.ai.data.remote.toDomain
import com.smartstudent.ai.data.remote.toDto
import com.smartstudent.ai.data.remote.toPlanGeneration
import com.smartstudent.ai.domain.model.AvailabilitySlot
import com.smartstudent.ai.domain.model.PlanGeneration
import com.smartstudent.ai.domain.model.StudyPlan
import com.smartstudent.ai.domain.model.StudyPlanRequest
import com.smartstudent.ai.domain.model.StudyPlanStatus
import kotlinx.serialization.json.Json
import retrofit2.HttpException
import java.time.ZoneId

/**
 * Study plans through the backend (contract v0.3 study plans and v0.4 jobs, plus the v0.5 proposals). Stateless:
 * the ViewModel keeps the job and plan ids. Every failure is an [AppException].
 */
class NetworkStudyPlanRepository(
    private val api: StudyPlanApi,
    private val jobs: JobApi,
    private val json: Json = NetworkModule.json,
    private val zoneProvider: () -> ZoneId = ZoneId::systemDefault,
) : StudyPlanRepository {

    override suspend fun getCurrentPlan(): StudyPlan? {
        val zone = zoneProvider()
        return try {
            apiCall(json) { api.getCurrent().toDomain(zone) }
        } catch (_: AppException.NotFound) {
            null
        }
    }

    override suspend fun getPlan(id: String): StudyPlan {
        val zone = zoneProvider()
        return apiCall(json) { api.getPlan(id).toDomain(zone) }
    }

    override suspend fun startGeneration(request: StudyPlanRequest): String = apiCall(json) {
        val job = api.generate(request.toDto())
        if (job.id.isBlank()) throw AppException.Server()
        // Checks that it's a study-plan job, so later polls can't mistake another job's result for a plan.
        job.toPlanGeneration()
        job.id
    }

    override suspend fun getGeneration(jobId: String): PlanGeneration = apiCall(json) { jobs.getJob(jobId).toPlanGeneration() }

    override suspend fun confirmPlan(id: String): StudyPlan {
        val zone = zoneProvider()
        return try {
            apiCall(json) { api.confirm(id).toDomain(zone) }
        } catch (e: AppException.Conflict) {
            // 409: already confirmed, e.g. a retried confirm whose first try went through. That's what the student wanted.
            val plan = getPlan(id)
            if (plan.status == StudyPlanStatus.CONFIRMED) plan else throw e
        }
    }

    override suspend fun discardPlan(id: String) {
        try {
            apiCall(json) {
                // Response<Unit> doesn't throw on error codes by itself.
                val response = api.discard(id)
                if (!response.isSuccessful) throw HttpException(response)
            }
        } catch (_: AppException.NotFound) {
            // Already gone (expired, or a retried discard that went through).
        }
    }
}

/** Weekly free times through the backend (contract v0.5 proposal). */
class NetworkAvailabilityRepository(
    private val api: AvailabilityApi,
    private val json: Json = NetworkModule.json,
) : AvailabilityRepository {
    override suspend fun getAvailability(): List<AvailabilitySlot> = apiCall(json) { api.getAvailability().toDomain() }

    override suspend fun saveAvailability(slots: List<AvailabilitySlot>): List<AvailabilitySlot> =
        apiCall(json) { api.saveAvailability(slots.toAvailabilityDto()).toDomain() }
}
