package com.smartstudent.ai.data.repository

import com.smartstudent.ai.data.AppException
import com.smartstudent.ai.domain.model.PlanGeneration
import com.smartstudent.ai.domain.model.StudyPlanRequest
import com.smartstudent.ai.domain.model.StudyPlanStatus
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import java.time.Clock
import java.time.LocalDate
import java.time.ZoneOffset

class FakeStudyPlanRepositoryTest {

    private val today = LocalDate.of(2026, 11, 25)
    private val clock = Clock.fixed(today.atTime(8, 0).toInstant(ZoneOffset.UTC), ZoneOffset.UTC)
    private val repository = FakeStudyPlanRepository(
        taskRepository = FakeTaskRepository(clock, latencyMillis = 0),
        availabilityRepository = FakeAvailabilityRepository(latencyMillis = 0),
        clock = clock,
        latencyMillis = 0,
        pollsUntilDone = 2,
    )
    private val week = StudyPlanRequest(today, today.plusDays(6))

    @Test
    fun `a job runs for a few polls, then its plan is a suggestion until confirmed`() = runTest {
        val jobId = repository.startGeneration(week)

        assertEquals(PlanGeneration.Running, repository.getGeneration(jobId))
        assertEquals(PlanGeneration.Running, repository.getGeneration(jobId))
        val planId = (repository.getGeneration(jobId) as PlanGeneration.Succeeded).planId

        val plan = repository.getPlan(planId)
        assertEquals(StudyPlanStatus.PROPOSED, plan.status)
        assertTrue(plan.sessions.isNotEmpty())
        assertEquals(FakeStudyPlanRepository.SAMPLE_SUMMARY, plan.summary)
        assertNull(repository.getCurrentPlan())

        val confirmed = repository.confirmPlan(planId)
        assertEquals(StudyPlanStatus.CONFIRMED, confirmed.status)
        assertEquals(confirmed, repository.getCurrentPlan())
        // A repeated confirm returns the confirmed plan.
        assertEquals(confirmed, repository.confirmPlan(planId))
    }

    @Test
    fun `a discarded suggestion is gone, and discarding it again succeeds`() = runTest {
        val jobId = repository.startGeneration(week)
        repeat(2) { repository.getGeneration(jobId) }
        val planId = (repository.getGeneration(jobId) as PlanGeneration.Succeeded).planId

        repository.discardPlan(planId)
        repository.discardPlan(planId)

        try {
            repository.getPlan(planId)
            fail("Expected NotFound")
        } catch (_: AppException.NotFound) {
        }
    }

    @Test
    fun `requests outside the limits are refused like the backend does`() = runTest {
        suspend fun refusal(request: StudyPlanRequest): String? = try {
            repository.startGeneration(request)
            null
        } catch (e: AppException.Server) {
            assertEquals(422, e.code)
            e.userMessage
        }

        assertEquals("The plan can't start in the past.", refusal(week.copy(startDate = today.minusDays(1))))
        assertEquals("A plan can cover at most 14 days.", refusal(week.copy(endDate = today.plusDays(14))))
        assertEquals("Choose at least one task.", refusal(week.copy(taskIds = emptyList())))
        assertTrue(refusal(week.copy(dailyStudyMinutes = 10))!!.startsWith("Daily study time"))
    }

    @Test
    fun `a plan without open tasks fails with a reason`() = runTest {
        val jobId = repository.startGeneration(week.copy(taskIds = listOf("missing")))
        repeat(2) { repository.getGeneration(jobId) }

        assertEquals(
            PlanGeneration.Failed("There are no open tasks to plan in this period."),
            repository.getGeneration(jobId),
        )
    }
}
