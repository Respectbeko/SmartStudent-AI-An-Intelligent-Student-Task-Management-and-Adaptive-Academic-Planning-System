package com.smartstudent.ai.data.repository

import com.smartstudent.ai.domain.model.AvailabilitySlot
import com.smartstudent.ai.domain.model.PlanGeneration
import com.smartstudent.ai.domain.model.StudyPlan
import com.smartstudent.ai.domain.model.StudyPlanRequest

/**
 * Study plans (Sprint 3). Implementations throw [com.smartstudent.ai.data.AppException] on failure.
 *
 * The AI proposes, the student decides: [startGeneration] only starts the planner. Its result is a PROPOSED plan
 * that changes nothing until [confirmPlan].
 */
interface StudyPlanRepository {
    /** The confirmed plan in effect, or null when the student has none. */
    suspend fun getCurrentPlan(): StudyPlan?

    /** A plan by id. Throws NotFound when unknown, or Expired for a suggested plan older than 24 h. */
    suspend fun getPlan(id: String): StudyPlan

    /** Starts the planner and returns the id of its job. Throws Server (`422`) for a request the backend refuses. */
    suspend fun startGeneration(request: StudyPlanRequest): String

    /** Where the job [jobId] stands. Throws NotFound once the job is unknown or expired. */
    suspend fun getGeneration(jobId: String): PlanGeneration

    /**
     * Makes the suggested plan [id] the student's plan and returns it. Confirming a plan that's already
     * confirmed (e.g. a retry after a timeout) returns it too.
     */
    suspend fun confirmPlan(id: String): StudyPlan

    /** Throws away the suggested plan [id]. A plan that's already gone counts as discarded. */
    suspend fun discardPlan(id: String)
}

/** The student's weekly free times, which the planner fills with study sessions (contract v0.5 proposal). */
interface AvailabilityRepository {
    suspend fun getAvailability(): List<AvailabilitySlot>

    /** Replaces all slots with [slots] and returns what was saved. */
    suspend fun saveAvailability(slots: List<AvailabilitySlot>): List<AvailabilitySlot>
}
