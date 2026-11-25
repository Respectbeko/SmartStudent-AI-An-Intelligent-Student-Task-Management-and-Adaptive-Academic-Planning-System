package com.smartstudent.ai.data.repository

import com.smartstudent.ai.data.AppException
import com.smartstudent.ai.domain.model.AvailabilityOrder
import com.smartstudent.ai.domain.model.AvailabilitySlot
import com.smartstudent.ai.domain.model.PlanGeneration
import com.smartstudent.ai.domain.model.StudyPlan
import com.smartstudent.ai.domain.model.StudyPlanLimits
import com.smartstudent.ai.domain.model.StudyPlanRequest
import com.smartstudent.ai.domain.model.StudyPlanStatus
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import java.time.Clock
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.temporal.ChronoUnit

/**
 * In-memory study plans until the backend's planner runs (USE_BACKEND is false by default). Plans come from
 * [SamplePlanner], not from the AI, and say so in their summary. A job reports "running" for [pollsUntilDone]
 * polls, so the generating state is visible. [latencyMillis] simulates network delay; tests pass 0.
 * It checks requests like the backend (`422` with a student-readable text). Everything is lost when the process ends.
 */
class FakeStudyPlanRepository(
    private val taskRepository: TaskRepository,
    private val availabilityRepository: AvailabilityRepository,
    private val clock: Clock = Clock.systemDefaultZone(),
    private val latencyMillis: Long = 600,
    private val pollsUntilDone: Int = 2,
) : StudyPlanRepository {

    private class FakeJob(val planId: String?, val failure: String?, var pollsLeft: Int)

    private val lock = Mutex()
    private val plans = mutableMapOf<String, StudyPlan>()
    private val jobs = mutableMapOf<String, FakeJob>()
    private var currentId: String? = null
    private var nextId = 1

    override suspend fun getCurrentPlan(): StudyPlan? {
        simulateLatency()
        return lock.withLock { currentId?.let(plans::get) }
    }

    override suspend fun getPlan(id: String): StudyPlan {
        simulateLatency()
        return lock.withLock { plans[id] } ?: throw AppException.NotFound()
    }

    override suspend fun startGeneration(request: StudyPlanRequest): String {
        simulateLatency()
        val today = LocalDate.now(clock)
        val refusal = when {
            request.startDate < today -> "The plan can't start in the past."
            request.endDate < request.startDate -> "The end date must be on or after the start date."
            ChronoUnit.DAYS.between(request.startDate, request.endDate) >= StudyPlanLimits.MAX_DAYS ->
                "A plan can cover at most ${StudyPlanLimits.MAX_DAYS} days."
            request.dailyStudyMinutes != null &&
                request.dailyStudyMinutes !in StudyPlanLimits.MIN_DAILY_MINUTES..StudyPlanLimits.MAX_DAILY_MINUTES ->
                "Daily study time must be between ${StudyPlanLimits.MIN_DAILY_MINUTES} and ${StudyPlanLimits.MAX_DAILY_MINUTES} minutes."
            request.taskIds != null && request.taskIds.isEmpty() -> "Choose at least one task."
            else -> null
        }
        if (refusal != null) throw AppException.Server(refusal, 422)

        val tasks = taskRepository.observeTasks().first()
        val availability = availabilityRepository.getAvailability()
        val now = LocalDateTime.now(clock)
        return lock.withLock {
            val result = SamplePlanner.plan(tasks, request, availability, now, newSessionId = { "s${nextId++}" })
            val jobId = "j${nextId++}"
            jobs[jobId] = if (result.sessions.isEmpty() && result.unscheduled.isEmpty()) {
                FakeJob(planId = null, failure = "There are no open tasks to plan in this period.", pollsLeft = pollsUntilDone)
            } else {
                val plan = StudyPlan(
                    id = "p${nextId++}",
                    status = StudyPlanStatus.PROPOSED,
                    sessions = result.sessions,
                    unscheduled = result.unscheduled,
                    summary = SAMPLE_SUMMARY,
                    startDate = request.startDate,
                    endDate = request.endDate,
                )
                plans[plan.id] = plan
                FakeJob(planId = plan.id, failure = null, pollsLeft = pollsUntilDone)
            }
            jobId
        }
    }

    override suspend fun getGeneration(jobId: String): PlanGeneration {
        simulateLatency()
        return lock.withLock {
            val job = jobs[jobId] ?: throw AppException.NotFound()
            when {
                job.pollsLeft > 0 -> {
                    job.pollsLeft--
                    PlanGeneration.Running
                }
                job.planId != null -> PlanGeneration.Succeeded(job.planId)
                else -> PlanGeneration.Failed(job.failure)
            }
        }
    }

    override suspend fun confirmPlan(id: String): StudyPlan {
        simulateLatency()
        return lock.withLock {
            val plan = plans[id] ?: throw AppException.NotFound()
            if (plan.status == StudyPlanStatus.CONFIRMED) return@withLock plan
            // The plan it replaces is dropped; the backend may keep it as history.
            currentId?.let(plans::remove)
            val confirmed = plan.copy(status = StudyPlanStatus.CONFIRMED)
            plans[id] = confirmed
            currentId = id
            confirmed
        }
    }

    override suspend fun discardPlan(id: String) {
        simulateLatency()
        lock.withLock {
            val plan = plans[id] ?: return@withLock
            if (plan.status == StudyPlanStatus.CONFIRMED) throw AppException.Conflict("This plan is already confirmed.")
            plans.remove(id)
        }
    }

    private suspend fun simulateLatency() {
        if (latencyMillis > 0) delay(latencyMillis)
    }

    companion object {
        const val SAMPLE_SUMMARY = "Sample plan made on this device: the AI planner isn't connected yet."
    }
}

/** In-memory weekly free times until the backend has them. Starts empty; lost when the process ends. */
class FakeAvailabilityRepository(private val latencyMillis: Long = 600) : AvailabilityRepository {
    @Volatile private var slots: List<AvailabilitySlot> = emptyList()

    override suspend fun getAvailability(): List<AvailabilitySlot> {
        if (latencyMillis > 0) delay(latencyMillis)
        return slots
    }

    override suspend fun saveAvailability(slots: List<AvailabilitySlot>): List<AvailabilitySlot> {
        if (latencyMillis > 0) delay(latencyMillis)
        this.slots = slots.sortedWith(AvailabilityOrder)
        return this.slots
    }
}
