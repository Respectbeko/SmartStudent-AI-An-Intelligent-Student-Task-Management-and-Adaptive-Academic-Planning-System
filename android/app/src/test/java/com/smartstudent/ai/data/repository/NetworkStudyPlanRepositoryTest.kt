package com.smartstudent.ai.data.repository

import com.smartstudent.ai.data.AppException
import com.smartstudent.ai.data.remote.NetworkModule
import com.smartstudent.ai.domain.model.AvailabilitySlot
import com.smartstudent.ai.domain.model.PlanGeneration
import com.smartstudent.ai.domain.model.StudyPlanRequest
import com.smartstudent.ai.domain.model.StudyPlanStatus
import kotlinx.coroutines.test.runTest
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import retrofit2.create
import java.time.DayOfWeek
import java.time.LocalDate
import java.time.LocalTime
import java.time.ZoneId

/** NetworkStudyPlanRepository and NetworkAvailabilityRepository against a mock backend. */
class NetworkStudyPlanRepositoryTest {

    private val server = MockWebServer()
    private val zone: ZoneId = ZoneId.of("Europe/Istanbul") // UTC+3 all year
    private lateinit var plans: NetworkStudyPlanRepository
    private lateinit var availability: NetworkAvailabilityRepository

    @Before
    fun setUp() {
        server.start()
        val retrofit = NetworkModule.createRetrofit(
            baseUrl = server.url("/api/v1/").toString(),
            tokenProvider = { "test-token" },
            enableLogging = false,
            zoneProvider = { zone },
        )
        plans = NetworkStudyPlanRepository(retrofit.create(), retrofit.create(), zoneProvider = { zone })
        availability = NetworkAvailabilityRepository(retrofit.create())
    }

    @After
    fun tearDown() = server.close()

    private fun enqueue(code: Int, body: String = "") = server.enqueue(
        MockResponse.Builder().code(code).addHeader("Content-Type", "application/json").body(body).build(),
    )

    private fun job(status: String, resultId: String? = null, error: String? = null, type: String = "study_plan_generation") =
        """{"id":"j1","type":"$type","status":"$status","result_id":${resultId?.let { "\"$it\"" } ?: "null"},""" +
            """"error_message":${error?.let { "\"$it\"" } ?: "null"},"created_at":"2026-11-25T10:00:00Z","updated_at":"2026-11-25T10:00:01Z"}"""

    private fun planJson(status: String = "proposed", sessions: String = SESSION, extra: String = "") =
        """{"id":"p1","status":"$status","created_at":"2026-11-25T10:00:00Z","summary":"Front-loads the lab report.",""" +
            """"sessions":[$sessions],"unscheduled":[{"task_id":"t9","title":"Essay","reason":"Needs 6 h."}]$extra}"""

    private suspend inline fun <reified E : AppException> expectFailure(block: () -> Unit): E {
        val error = try {
            block()
            null
        } catch (e: AppException) {
            e
        }
        assertTrue("Expected ${E::class.simpleName} but got $error", error is E)
        return error as E
    }

    @Test
    fun `generate posts the request and returns the job id`() = runTest {
        enqueue(202, job("queued"))

        val jobId = plans.startGeneration(StudyPlanRequest(LocalDate.of(2026, 11, 30), LocalDate.of(2026, 12, 6), 90, listOf("t1")))

        assertEquals("j1", jobId)
        val request = server.takeRequest()
        assertEquals("POST", request.method)
        assertEquals("/api/v1/study-plans/generate", request.target)
        val body = Json.parseToJsonElement(request.body!!.utf8()).jsonObject
        assertEquals("2026-11-30", body["start_date"]!!.jsonPrimitive.content)
        assertEquals("2026-12-06", body["end_date"]!!.jsonPrimitive.content)
        assertEquals("90", body["daily_study_minutes"]!!.jsonPrimitive.content)
        assertEquals("t1", body["task_ids"]!!.jsonArray.single().jsonPrimitive.content)
    }

    @Test
    fun `all open tasks and no daily limit are sent as nulls being left out`() = runTest {
        enqueue(202, job("queued"))

        plans.startGeneration(StudyPlanRequest(LocalDate.of(2026, 11, 30), LocalDate.of(2026, 12, 6)))

        val body = Json.parseToJsonElement(server.takeRequest().body!!.utf8()).jsonObject
        // explicitNulls = false leaves them out; the contract reads a missing field as null.
        assertNull(body["task_ids"]?.takeUnless { it == JsonNull })
        assertNull(body["daily_study_minutes"]?.takeUnless { it == JsonNull })
    }

    @Test
    fun `job states map to running, succeeded and failed`() = runTest {
        enqueue(200, job("running"))
        enqueue(200, job("succeeded", resultId = "p1"))
        enqueue(200, job("failed", error = "No open tasks to plan."))
        enqueue(200, job("failed"))

        assertEquals(PlanGeneration.Running, plans.getGeneration("j1"))
        assertEquals(PlanGeneration.Succeeded("p1"), plans.getGeneration("j1"))
        assertEquals(PlanGeneration.Failed("No open tasks to plan."), plans.getGeneration("j1"))
        assertEquals(PlanGeneration.Failed(null), plans.getGeneration("j1"))
        assertEquals("/api/v1/jobs/j1", server.takeRequest().target)
    }

    @Test
    fun `a job that breaks the contract is a Server error`() = runTest {
        enqueue(200, job("succeeded")) // no result id
        enqueue(200, job("running", type = "task_extraction"))
        enqueue(200, job("paused"))

        expectFailure<AppException.Server> { plans.getGeneration("j1") }
        expectFailure<AppException.Server> { plans.getGeneration("j1") }
        expectFailure<AppException.Server> { plans.getGeneration("j1") }
    }

    @Test
    fun `a plan maps sessions to local time, sorted, with its period`() = runTest {
        val later = """{"id":"s2","task_id":null,"title":"Review","start_at":"2026-12-01T07:00:00Z","end_at":"2026-12-01T08:00:00Z","rationale":" "}"""
        enqueue(200, planJson(sessions = "$later,$SESSION", extra = ""","start_date":"2026-11-30","end_date":"2026-12-06""""))

        val plan = plans.getPlan("p1")

        assertEquals(StudyPlanStatus.PROPOSED, plan.status)
        assertEquals(listOf("s1", "s2"), plan.sessions.map { it.id })
        val first = plan.sessions.first()
        assertEquals(LocalDate.of(2026, 11, 30).atTime(18, 0), first.start) // 15:00Z in Istanbul
        assertEquals(90L, first.minutes)
        assertEquals("t1", first.taskId)
        assertNull(plan.sessions[1].taskId)
        assertNull(plan.sessions[1].rationale)
        assertEquals("Needs 6 h.", plan.unscheduled.single().reason)
        assertEquals(LocalDate.of(2026, 11, 30), plan.startDate)
        assertEquals(LocalDate.of(2026, 12, 6), plan.endDate)
    }

    @Test
    fun `a session that ends before it starts, or a time without an offset, is a Server error`() = runTest {
        enqueue(200, planJson(sessions = """{"id":"s1","title":"x","start_at":"2026-11-30T16:00:00Z","end_at":"2026-11-30T15:00:00Z"}"""))
        enqueue(200, planJson(sessions = """{"id":"s1","title":"x","start_at":"2026-11-30T15:00:00","end_at":"2026-11-30T16:00:00"}"""))

        expectFailure<AppException.Server> { plans.getPlan("p1") }
        expectFailure<AppException.Server> { plans.getPlan("p1") }
    }

    @Test
    fun `no current plan is null, and expired suggestions are Expired`() = runTest {
        enqueue(404, """{"detail":"No study plan."}""")
        enqueue(410, """{"detail":"This plan has expired."}""")

        assertNull(plans.getCurrentPlan())
        expectFailure<AppException.Expired> { plans.getPlan("p1") }
        assertEquals("/api/v1/study-plans/current", server.takeRequest().target)
    }

    @Test
    fun `a confirm answered 409 because it already went through returns the confirmed plan`() = runTest {
        enqueue(409, """{"detail":"Already confirmed."}""")
        enqueue(200, planJson(status = "confirmed"))

        val plan = plans.confirmPlan("p1")

        assertEquals(StudyPlanStatus.CONFIRMED, plan.status)
        val confirm = server.takeRequest()
        assertEquals("POST", confirm.method)
        assertEquals("/api/v1/study-plans/p1/confirm", confirm.target)
        assertEquals("/api/v1/study-plans/p1", server.takeRequest().target)
    }

    @Test
    fun `discard deletes the plan, and a plan that's already gone counts as discarded`() = runTest {
        enqueue(204)
        enqueue(404, """{"detail":"Not found."}""")
        enqueue(409, """{"detail":"This plan is already confirmed."}""")

        plans.discardPlan("p1")
        plans.discardPlan("p1")
        val conflict = expectFailure<AppException.Conflict> { plans.discardPlan("p1") }

        assertEquals("This plan is already confirmed.", conflict.userMessage)
        val request = server.takeRequest()
        assertEquals("DELETE", request.method)
        assertEquals("/api/v1/study-plans/p1", request.target)
    }

    @Test
    fun `free times are read and replaced in local time, sorted`() = runTest {
        enqueue(200, """{"slots":[{"day":"tuesday","start_time":"18:00","end_time":"20:00"},{"day":"monday","start_time":"09:00","end_time":"12:30"}]}""")
        enqueue(200, """{"slots":[{"day":"sunday","start_time":"10:00","end_time":"11:00"}]}""")

        val slots = availability.getAvailability()
        assertEquals(
            listOf(
                AvailabilitySlot(DayOfWeek.MONDAY, LocalTime.of(9, 0), LocalTime.of(12, 30)),
                AvailabilitySlot(DayOfWeek.TUESDAY, LocalTime.of(18, 0), LocalTime.of(20, 0)),
            ),
            slots,
        )

        val saved = availability.saveAvailability(listOf(AvailabilitySlot(DayOfWeek.SUNDAY, LocalTime.of(10, 0), LocalTime.of(11, 0))))
        assertEquals(DayOfWeek.SUNDAY, saved.single().day)

        server.takeRequest()
        val put = server.takeRequest()
        assertEquals("PUT", put.method)
        assertEquals("/api/v1/availability", put.target)
        assertEquals("""{"slots":[{"day":"sunday","start_time":"10:00","end_time":"11:00"}]}""", put.body!!.utf8())
    }

    @Test
    fun `a free time that breaks the contract is a Server error`() = runTest {
        enqueue(200, """{"slots":[{"day":"monday","start_time":"12:00","end_time":"09:00"}]}""")
        enqueue(200, """{"slots":[{"day":"someday","start_time":"09:00","end_time":"10:00"}]}""")

        expectFailure<AppException.Server> { availability.getAvailability() }
        expectFailure<AppException.Server> { availability.getAvailability() }
    }

    private companion object {
        const val SESSION =
            """{"id":"s1","task_id":"t1","title":"Lab report","start_at":"2026-11-30T15:00:00Z","end_at":"2026-11-30T16:30:00Z","rationale":"Due first."}"""
    }
}
