package com.smartstudent.ai.testing

import com.smartstudent.ai.data.repository.AvailabilityRepository
import com.smartstudent.ai.data.repository.StudyPlanRepository
import com.smartstudent.ai.domain.model.AvailabilitySlot
import com.smartstudent.ai.domain.model.PlanGeneration
import com.smartstudent.ai.domain.model.StudyPlan
import com.smartstudent.ai.domain.model.StudyPlanRequest

/** A [StudyPlanRepository] whose operations are lambdas; anything a test doesn't set fails loudly. */
class StubStudyPlanRepository(
    private val current: suspend () -> StudyPlan? = { null },
    private val get: suspend (String) -> StudyPlan = { unexpected("getPlan") },
    private val start: suspend (StudyPlanRequest) -> String = { unexpected("startGeneration") },
    private val generation: suspend (String) -> PlanGeneration = { unexpected("getGeneration") },
    private val confirm: suspend (String) -> StudyPlan = { unexpected("confirmPlan") },
    private val discard: suspend (String) -> Unit = { unexpected("discardPlan") },
) : StudyPlanRepository {
    override suspend fun getCurrentPlan(): StudyPlan? = current()
    override suspend fun getPlan(id: String): StudyPlan = get(id)
    override suspend fun startGeneration(request: StudyPlanRequest): String = start(request)
    override suspend fun getGeneration(jobId: String): PlanGeneration = generation(jobId)
    override suspend fun confirmPlan(id: String): StudyPlan = confirm(id)
    override suspend fun discardPlan(id: String) = discard(id)
}

/** An [AvailabilityRepository] whose operations are lambdas. */
class StubAvailabilityRepository(
    private val get: suspend () -> List<AvailabilitySlot> = { emptyList() },
    private val save: suspend (List<AvailabilitySlot>) -> List<AvailabilitySlot> = { unexpected("saveAvailability") },
) : AvailabilityRepository {
    override suspend fun getAvailability(): List<AvailabilitySlot> = get()
    override suspend fun saveAvailability(slots: List<AvailabilitySlot>): List<AvailabilitySlot> = save(slots)
}

private fun unexpected(name: String): Nothing = throw AssertionError("$name was not expected in this test")
