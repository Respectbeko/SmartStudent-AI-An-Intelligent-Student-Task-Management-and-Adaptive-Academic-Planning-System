package com.smartstudent.ai.data.remote

import com.smartstudent.ai.data.remote.api.TaskApi
import com.smartstudent.ai.data.remote.dto.ConfirmProposalsRequest
import com.smartstudent.ai.data.remote.dto.ConfirmedProposalDto
import com.smartstudent.ai.data.remote.dto.TaskCreateRequest
import com.smartstudent.ai.data.remote.dto.TaskStatusDto
import kotlinx.coroutines.test.runTest
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Before
import org.junit.Test
import retrofit2.create
import java.time.ZoneId

/** Verifies the HTTP method, path, query, headers and body that TaskApi actually sends. */
class TaskApiTest {

    private val server = MockWebServer()
    private var token: String? = "test-token"
    private lateinit var api: TaskApi

    private val taskJson = """{"id":"1","title":"Essay","due_at":"2026-11-20T10:00:00Z",
        "created_at":"2026-11-01T10:00:00Z","updated_at":"2026-11-01T10:00:00Z"}"""

    @Before
    fun setUp() {
        server.start()
        api = NetworkModule.createRetrofit(
            baseUrl = server.url("/api/v1/").toString(),
            tokenProvider = { token },
            enableLogging = false,
            zoneProvider = { ZoneId.of("Europe/Istanbul") },
        ).create()
    }

    @After
    fun tearDown() = server.close()

    private fun enqueueJson(body: String, code: Int = 200) = server.enqueue(
        MockResponse.Builder().code(code).addHeader("Content-Type", "application/json").body(body).build(),
    )

    @Test
    fun `getTasks sends GET with status filter and bearer token`() = runTest {
        enqueueJson("[$taskJson]")

        val tasks = api.getTasks(status = TaskStatusDto.IN_PROGRESS.wireValue)

        val request = server.takeRequest()
        assertEquals("GET", request.method)
        assertEquals("/api/v1/tasks?status=in_progress", request.target)
        assertEquals("Bearer test-token", request.headers["Authorization"])
        assertEquals("Europe/Istanbul", request.headers["X-Timezone"])
        assertEquals("Essay", tasks.single().title)
    }

    @Test
    fun `no token means no Authorization header`() = runTest {
        token = null
        enqueueJson("[]")

        api.getTasks()

        assertNull(server.takeRequest().headers["Authorization"])
    }

    @Test
    fun `createTask posts snake_case json`() = runTest {
        enqueueJson(taskJson, code = 201)

        api.createTask(TaskCreateRequest(title = "Essay", dueAt = "2026-11-20T10:00:00Z"))

        val request = server.takeRequest()
        assertEquals("POST", request.method)
        assertEquals("/api/v1/tasks", request.target)
        assertEquals(
            """{"title":"Essay","due_at":"2026-11-20T10:00:00Z","due_date_only":false,"priority":"medium"}""",
            request.body?.utf8(),
        )
    }

    @Test
    fun `confirmProposals posts to the proposals path and returns created tasks`() = runTest {
        enqueueJson("[$taskJson]", code = 201)

        val created = api.confirmProposals(
            ConfirmProposalsRequest(
                listOf(ConfirmedProposalDto(proposalId = "pt1", title = "Essay", dueAt = "2026-11-20T10:00:00Z")),
            ),
        )

        val request = server.takeRequest()
        assertEquals("POST", request.method)
        assertEquals("/api/v1/tasks/proposals/confirm", request.target)
        assertEquals("Essay", created.single().title)
    }

    @Test
    fun `deleteTask accepts 204 No Content`() = runTest {
        server.enqueue(MockResponse.Builder().code(204).build())

        val response = api.deleteTask("1")

        assertEquals("DELETE", server.takeRequest().method)
        assertEquals(204, response.code())
    }
}
