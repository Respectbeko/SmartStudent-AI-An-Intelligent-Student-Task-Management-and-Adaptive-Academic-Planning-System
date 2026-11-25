package com.smartstudent.ai.data.repository

import com.smartstudent.ai.data.AppException
import com.smartstudent.ai.data.remote.NetworkModule
import com.smartstudent.ai.domain.model.Citation
import com.smartstudent.ai.domain.model.TaskCategory
import com.smartstudent.ai.domain.model.TaskPriority
import kotlinx.coroutines.test.runTest
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import retrofit2.create
import java.time.LocalDateTime
import java.time.ZoneId

/** NetworkChatRepository against a mock backend: the request sent, reply mapping and error translation. */
class NetworkChatRepositoryTest {

    private val server = MockWebServer()
    private var zone: ZoneId = ZoneId.of("Europe/Istanbul") // UTC+3 all year
    private lateinit var repository: NetworkChatRepository

    @Before
    fun setUp() {
        server.start()
        val retrofit = NetworkModule.createRetrofit(
            baseUrl = server.url("/api/v1/").toString(),
            tokenProvider = { "test-token" },
            enableLogging = false,
            zoneProvider = { zone },
        )
        repository = NetworkChatRepository(retrofit.create(), zoneProvider = { zone })
    }

    @After
    fun tearDown() = server.close()

    private fun enqueue(code: Int, body: String = "") = server.enqueue(
        MockResponse.Builder().code(code).addHeader("Content-Type", "application/json").body(body).build(),
    )

    private fun reply(role: String = "assistant", content: String = "Noted.", extra: String = "") =
        """{"conversation_id":"c1","reply":{"id":"m2","role":"$role","content":"$content","created_at":"2026-11-17T10:00:00Z"$extra}}"""

    /** Most tests don't care about the client message id. */
    private suspend fun NetworkChatRepository.send(message: String, conversationId: String?) =
        send(message, conversationId, clientMessageId = "cm-1")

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
    fun `send posts the message and conversation id with the bearer token`() = runTest {
        enqueue(200, reply())
        enqueue(200, reply())

        repository.send("Hi", conversationId = null, clientMessageId = "cm-1")
        repository.send("And then?", conversationId = "c1", clientMessageId = "cm-2")

        val first = server.takeRequest()
        assertEquals("POST", first.method)
        assertEquals("/api/v1/chat/messages", first.target)
        assertEquals("Bearer test-token", first.headers["Authorization"])
        assertEquals("""{"message":"Hi","client_message_id":"cm-1"}""", first.body?.utf8())
        assertEquals(
            """{"message":"And then?","conversation_id":"c1","client_message_id":"cm-2"}""",
            server.takeRequest().body?.utf8(),
        )
    }

    @Test
    fun `a reply maps text, citations and proposed tasks`() = runTest {
        enqueue(
            200,
            reply(
                extra = """,
                "citations":[{"document_id":"d1","document_name":"Syllabus.pdf","page":3,"excerpt":"Lab report due Friday"},
                             {"document_id":"d2","document_name":"Grades.xlsx","location":"Sheet 'Grades', rows 4-9","excerpt":"…"}],
                "proposed_tasks":[{"id":"p1","title":"Physics lab report","course":"PHYS 101","due_at":"2026-11-21T14:00:00Z",
                                   "priority":"high","evidence":"Lab report due Friday","expires_at":"2026-11-18T10:00:00Z"},
                                  {"id":"p2","title":"Read chapter 4","evidence":" "}]""",
            ),
        )

        val result = repository.send("What's due?", conversationId = null)

        assertEquals("c1", result.conversationId)
        assertEquals("m2", result.id)
        assertEquals("Noted.", result.text)
        assertEquals(
            listOf(
                Citation("d1", "Syllabus.pdf", page = 3, excerpt = "Lab report due Friday"),
                Citation("d2", "Grades.xlsx", location = "Sheet 'Grades', rows 4-9", excerpt = "…"),
            ),
            result.citations,
        )
        val (timed, open) = result.proposedTasks
        assertEquals("p1", timed.id)
        assertEquals("PHYS 101", timed.course)
        assertEquals(LocalDateTime.of(2026, 11, 21, 17, 0), timed.dueAt) // 14:00 UTC is 17:00 in Istanbul
        assertFalse(timed.dueDateOnly)
        assertEquals(TaskPriority.HIGH, timed.priority)
        assertEquals("Lab report due Friday", timed.evidence)
        assertNull(open.dueAt)
        assertEquals("", open.course)
        assertNull("A blank evidence passage is treated as none", open.evidence)
    }

    @Test
    fun `a date-only proposal keeps its day in another time zone`() = runTest {
        zone = ZoneId.of("Asia/Tokyo") // Set as 20 Nov 23:59 in Istanbul (20:59Z), which is 21 Nov 05:59 in Tokyo.
        enqueue(200, reply(extra = ""","proposed_tasks":[{"id":"p1","title":"Essay","due_at":"2026-11-20T20:59:00Z","due_date_only":true}]"""))

        val proposal = repository.send("Essay due on the 20th", conversationId = null).proposedTasks.single()

        assertEquals(LocalDateTime.of(2026, 11, 20, 23, 59), proposal.dueAt)
        assertTrue(proposal.dueDateOnly)
    }

    @Test
    fun `a date-only proposal with only due_date keeps its deadline and day`() = runTest {
        zone = ZoneId.of("America/Los_Angeles")
        enqueue(
            200,
            reply(extra = ""","proposed_tasks":[{"id":"p1","title":"Essay","due_date_only":true,"due_date":"2026-12-04"},
                                                 {"id":"p2","title":"Quiz","due_date_only":true,"due_date":"2026-12-05",
                                                  "due_at":"2026-12-05T20:59:00Z"}]"""),
        )

        val (onlyDate, both) = repository.send("Essay by Dec 4, quiz on Dec 5", conversationId = null).proposedTasks

        assertEquals(LocalDateTime.of(2026, 12, 4, 23, 59), onlyDate.dueAt)
        assertTrue(onlyDate.dueDateOnly)
        // due_date wins: 20:59Z would be 12:59 on Dec 5 in Los Angeles, but the day is what counts.
        assertEquals(LocalDateTime.of(2026, 12, 5, 23, 59), both.dueAt)
        assertTrue(both.dueDateOnly)
    }

    @Test
    fun `a proposal's category is mapped, and an unknown one is not set`() = runTest {
        enqueue(
            200,
            reply(extra = ""","proposed_tasks":[{"id":"p1","title":"Lab","category":"assignment"},
                                                 {"id":"p2","title":"Talk","category":"keynote"},
                                                 {"id":"p3","title":"Other"}]"""),
        )

        val categories = repository.send("Tasks?", conversationId = null).proposedTasks.map { it.category }

        assertEquals(listOf(TaskCategory.ASSIGNMENT, null, null), categories)
    }

    @Test
    fun `503 is ServiceUnavailable with the backend's text`() = runTest {
        enqueue(503, """{"detail":"The assistant is busy, try again in a minute."}""")

        val e = expectFailure<AppException.ServiceUnavailable> { repository.send("Hi", null) }

        assertEquals("The assistant is busy, try again in a minute.", e.userMessage)
    }

    @Test
    fun `422 is a Server error with the backend's text`() = runTest {
        enqueue(422, """{"detail":"Message is too long"}""")

        val e = expectFailure<AppException.Server> { repository.send("Hi", null) }

        assertEquals("Message is too long", e.userMessage)
        assertEquals(422, e.code)
    }

    @Test
    fun `no connection is a Network error`() = runTest {
        server.close()

        expectFailure<AppException.Network> { repository.send("Hi", null) }
    }

    @Test
    fun `a reply that isn't the assistant's is a Server error`() = runTest {
        enqueue(200, reply(role = "user"))
        enqueue(200, reply(role = "system")) // Not in the contract: role has no default, so decoding fails.

        expectFailure<AppException.Server> { repository.send("Hi", null) }
        expectFailure<AppException.Server> { repository.send("Hi", null) }
    }

    @Test
    fun `a proposal deadline without an offset is a Server error`() = runTest {
        enqueue(200, reply(extra = ""","proposed_tasks":[{"id":"p1","title":"Essay","due_at":"2026-11-20T20:59:00"}]"""))

        expectFailure<AppException.Server> { repository.send("Hi", null) }
    }

    @Test
    fun `a reply with no text and no proposals is a Server error, but proposals alone are fine`() = runTest {
        enqueue(200, reply(content = " "))
        enqueue(200, reply(content = "", extra = ""","proposed_tasks":[{"id":"p1","title":"Essay"}]"""))

        expectFailure<AppException.Server> { repository.send("Hi", null) }
        assertEquals("Essay", repository.send("Hi", null).proposedTasks.single().title)
    }

    @Test
    fun `a reply with a blank conversation id is a Server error`() = runTest {
        enqueue(200, reply().replace(""""conversation_id":"c1"""", """"conversation_id":" """"))

        expectFailure<AppException.Server> { repository.send("Hi", null) }
    }
}
