package com.smartstudent.ai.data.repository

import com.smartstudent.ai.data.AppException
import com.smartstudent.ai.data.remote.NetworkModule
import com.smartstudent.ai.data.session.SessionState
import com.smartstudent.ai.domain.model.ConfirmedProposal
import com.smartstudent.ai.domain.model.Session
import com.smartstudent.ai.domain.model.Task
import com.smartstudent.ai.domain.model.TaskDraft
import com.smartstudent.ai.domain.model.TaskPriority
import com.smartstudent.ai.domain.model.TaskStatus
import com.smartstudent.ai.domain.model.User
import com.smartstudent.ai.testing.InMemorySessionStore
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.UnconfinedTestDispatcher
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeout
import mockwebserver3.Dispatcher
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import mockwebserver3.RecordedRequest
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import retrofit2.create
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.LocalTime
import java.time.ZoneId
import java.util.Collections
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger

/** NetworkTaskRepository against a mock backend: requests sent, mapping, error translation and the cache. */
class NetworkTaskRepositoryTest {

    private val server = MockWebServer()
    private val istanbul = ZoneId.of("Europe/Istanbul") // UTC+3 all year
    private lateinit var repository: NetworkTaskRepository

    /** The repository's clock, in nanoseconds. Tests move it to make the cache go stale. */
    private var now = 0L

    private fun advancePastFreshTime() {
        now += TimeUnit.SECONDS.toNanos(TASK_CACHE_FRESH_SECONDS + 1)
    }

    @Before
    fun setUp() {
        server.start()
        val retrofit = NetworkModule.createRetrofit(
            baseUrl = server.url("/api/v1/").toString(),
            tokenProvider = { "test-token" },
            enableLogging = false,
            zoneProvider = { istanbul },
        )
        repository = NetworkTaskRepository(retrofit.create(), zoneProvider = { istanbul }, nanoTime = { now })
    }

    @After
    fun tearDown() = server.close()

    private fun taskJson(
        id: String,
        title: String = "Task $id",
        dueAt: String? = "2026-11-20T10:00:00Z",
        dueDateOnly: Boolean = false,
        status: String = "todo",
    ) = """{"id":"$id","title":"$title","due_at":${dueAt?.let { "\"$it\"" } ?: "null"},"due_date_only":$dueDateOnly,
        "status":"$status","created_at":"2026-11-01T10:00:00Z","updated_at":"2026-11-01T10:00:00Z"}"""

    private fun enqueue(code: Int, body: String = "") = server.enqueue(
        MockResponse.Builder().code(code).addHeader("Content-Type", "application/json").body(body).build(),
    )

    private fun RecordedRequest.bodyText() = body?.utf8()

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

    /**
     * Collects [flow] and returns the list it fills, so cache updates can be observed. The cache is a StateFlow,
     * which drops values a slow collector misses; pass an unconfined [dispatcher] to see every emission.
     */
    private fun <T> TestScope.collectAll(flow: Flow<T>, dispatcher: CoroutineDispatcher = Dispatchers.IO): MutableList<T> {
        val values = Collections.synchronizedList(mutableListOf<T>())
        backgroundScope.launch(dispatcher) { flow.collect { values += it } }
        return values
    }

    /** Waits on real time, because the mock server answers on its own threads. */
    private suspend fun <T> awaitLast(values: List<T>, predicate: (T) -> Boolean): T = withContext(Dispatchers.Default) {
        withTimeout(5_000) {
            var snapshot = synchronized(values) { values.toList() }
            while (snapshot.isEmpty() || !predicate(snapshot.last())) {
                delay(10)
                snapshot = synchronized(values) { values.toList() }
            }
            snapshot.last()
        }
    }

    // --- Loading ---

    @Test
    fun `observeTasks loads the list, converts to local time and sorts deadlines first`() = runTest {
        enqueue(200, "[${taskJson("1", dueAt = null)},${taskJson("2", dueAt = "2026-11-20T20:59:00Z", dueDateOnly = true)}]")

        val tasks = repository.observeTasks().first()

        val request = server.takeRequest()
        assertEquals("GET", request.method)
        assertEquals("/api/v1/tasks", request.target)
        assertEquals(listOf("2", "1"), tasks.map(Task::id))
        // 20:59 UTC is 23:59 in Istanbul: a date-only deadline on the 20th.
        assertEquals(LocalDateTime.of(2026, 11, 20, 23, 59), tasks[0].dueAt)
        assertTrue(tasks[0].dueDateOnly)
        assertNull(tasks[1].dueAt)
    }

    @Test
    fun `observeTasks failure is an AppException with the backend's detail`() = runTest {
        enqueue(500, """{"detail":"Database is down"}""")

        val e = expectFailure<AppException.Server> { repository.observeTasks().first() }

        assertEquals("Database is down", e.userMessage)
        assertEquals(500, e.code)
    }

    @Test
    fun `observeTasks maps 503 to ServiceUnavailable`() = runTest {
        enqueue(503)

        expectFailure<AppException.ServiceUnavailable> { repository.observeTasks().first() }
    }

    @Test
    fun `observeTask and getTask return null for 404`() = runTest {
        enqueue(404, """{"detail":"Task not found"}""")
        enqueue(404, """{"detail":"Task not found"}""")

        assertNull(repository.observeTask("9").first())
        assertNull(repository.getTask("9"))
        assertEquals("/api/v1/tasks/9", server.takeRequest().target)
    }

    @Test
    fun `a body that breaks the contract is a Server error`() = runTest {
        enqueue(200, """{"id":"1"}""") // title and timestamps missing

        expectFailure<AppException.Server> { repository.getTask("1") }
    }

    @Test
    fun `a due_at without an offset is a Server error, on loads and on saves`() = runTest {
        enqueue(200, "[${taskJson("1")},${taskJson("2", dueAt = "2026-11-20T10:00:00")}]")
        enqueue(200, taskJson("3", dueAt = "2026-11-20T10:00:00"))

        expectFailure<AppException.Server> { repository.observeTasks().first() }
        expectFailure<AppException.Server> { repository.createTask(TaskDraft(title = "Essay")) }
    }

    // --- Writes ---

    @Test
    fun `createTask sends trimmed values, omits blank fields and sends date-only deadlines as 23_59 local with due_date`() = runTest {
        enqueue(201, taskJson("7", title = "Essay", dueAt = "2026-11-20T20:59:00Z", dueDateOnly = true))

        val created = repository.createTask(
            TaskDraft(title = "  Essay ", course = "  ", description = "", dueDate = LocalDate.of(2026, 11, 20), priority = TaskPriority.HIGH),
        )

        val request = server.takeRequest()
        assertEquals("POST", request.method)
        assertEquals("/api/v1/tasks", request.target)
        assertEquals(
            """{"title":"Essay","due_at":"2026-11-20T23:59:00+03:00","due_date_only":true,"due_date":"2026-11-20","priority":"high"}""",
            request.bodyText(),
        )
        assertEquals("7", created.id)
    }

    @Test
    fun `updateTask sends every field and clears removed ones with explicit nulls`() = runTest {
        enqueue(200, taskJson("1", title = "Essay", dueAt = null))

        repository.updateTask("1", TaskDraft(title = "Essay ", course = "", description = " ", dueDate = null))

        val request = server.takeRequest()
        assertEquals("PATCH", request.method)
        assertEquals("/api/v1/tasks/1", request.target)
        assertEquals(
            """{"title":"Essay","due_date_only":false,"priority":"medium","description":null,"course":null,"due_at":null,"due_date":null,"estimated_minutes":null}""",
            request.bodyText(),
        )
    }

    @Test
    fun `updateTask with a timed deadline sends no nulls except a cleared due_date`() = runTest {
        enqueue(200, taskJson("1"))

        repository.updateTask(
            "1",
            TaskDraft(title = "Essay", course = "HIST 110", description = "Draft", dueDate = LocalDate.of(2026, 11, 20), dueTime = LocalTime.of(13, 0)),
        )

        assertEquals(
            """{"title":"Essay","description":"Draft","course":"HIST 110","due_at":"2026-11-20T13:00:00+03:00","due_date_only":false,"priority":"medium","due_date":null,"estimated_minutes":null}""",
            server.takeRequest().bodyText(),
        )
    }

    @Test
    fun `setStatus patches only the status`() = runTest {
        enqueue(200, taskJson("1", status = "done"))

        val task = repository.setStatus("1", TaskStatus.DONE)

        assertEquals("""{"status":"done"}""", server.takeRequest().bodyText())
        assertEquals(TaskStatus.DONE, task.status)
    }

    @Test
    fun `deleteTask sends DELETE and treats an error code as a failure`() = runTest {
        server.enqueue(MockResponse.Builder().code(204).build())
        enqueue(500, """{"detail":"Try again later"}""")

        repository.deleteTask("1")
        val e = expectFailure<AppException.Server> { repository.deleteTask("2") }

        assertEquals("DELETE", server.takeRequest().method)
        assertEquals("Try again later", e.userMessage)
    }

    @Test
    fun `confirmProposals posts the edited proposals and maps 410 to Expired`() = runTest {
        enqueue(201, "[${taskJson("8", title = "Lab report")}]")
        enqueue(410, """{"detail":"Proposal expired"}""")
        val proposals = listOf(ConfirmedProposal("pt1", TaskDraft(title = "Lab report", course = "PHYS 102")))

        val created = repository.confirmProposals(proposals)
        expectFailure<AppException.Expired> { repository.confirmProposals(proposals) }

        val request = server.takeRequest()
        assertEquals("/api/v1/tasks/proposals/confirm", request.target)
        assertEquals(
            """{"tasks":[{"proposal_id":"pt1","title":"Lab report","course":"PHYS 102","due_date_only":false,"priority":"medium"}]}""",
            request.bodyText(),
        )
        assertEquals(listOf("8"), created.map(Task::id))
    }

    // --- Cache: writes show on open screens without another request ---

    @Test
    fun `refreshTasks loads the list even while it's fresh, and the observed list shows the result`() = runTest {
        enqueue(200, "[${taskJson("1")},${taskJson("2")}]")
        val lists = collectAll(repository.observeTasks())
        awaitLast(lists) { it.size == 2 }

        // Still fresh (no time passed), but the student asked: task 2 was deleted and task 3 added on another device.
        enqueue(200, "[${taskJson("1")},${taskJson("3")}]")
        repository.refreshTasks()

        awaitLast(lists) { list -> list.map(Task::id) == listOf("1", "3") }
        assertEquals(2, server.requestCount)
        assertEquals("/api/v1/tasks", server.takeRequest().target)
        assertEquals("/api/v1/tasks", server.takeRequest().target)
    }

    @Test
    fun `a failed refresh throws an AppException and keeps the cached list`() = runTest {
        enqueue(200, "[${taskJson("1")},${taskJson("2")}]")
        val lists = collectAll(repository.observeTasks())
        awaitLast(lists) { it.size == 2 }

        enqueue(503, """{"detail":"Database is down"}""")
        val error = expectFailure<AppException.ServiceUnavailable> { repository.refreshTasks() }

        assertEquals("Database is down", error.userMessage)
        assertEquals(listOf("1", "2"), lists.last().map(Task::id))
        // The list loaded before is still fresh, so the next screen doesn't ask the backend again.
        assertEquals(listOf("1", "2"), repository.observeTasks().first().map(Task::id))
        assertEquals(2, server.requestCount)
    }

    @Test
    fun `writes update an observed list without reloading it`() = runTest {
        enqueue(200, "[${taskJson("1")},${taskJson("2")}]")
        val lists = collectAll(repository.observeTasks())
        awaitLast(lists) { it.size == 2 }

        enqueue(201, taskJson("3", dueAt = null))
        repository.createTask(TaskDraft(title = "Task 3"))
        awaitLast(lists) { list -> list.map(Task::id) == listOf("1", "2", "3") }

        enqueue(200, taskJson("1", status = "done"))
        repository.setStatus("1", TaskStatus.DONE)
        awaitLast(lists) { list -> list.first { it.id == "1" }.status == TaskStatus.DONE }

        server.enqueue(MockResponse.Builder().code(204).build())
        repository.deleteTask("2")
        awaitLast(lists) { list -> list.map(Task::id) == listOf("1", "3") }

        enqueue(201, "[${taskJson("4")}]")
        repository.confirmProposals(listOf(ConfirmedProposal("pt1", TaskDraft(title = "Task 4"))))
        awaitLast(lists) { list -> list.any { it.id == "4" } }

        // One GET for the list, then only the writes.
        assertEquals(5, server.requestCount)
    }

    @Test
    fun `an observed task follows edits and becomes null after a delete`() = runTest {
        enqueue(200, taskJson("1", title = "Old title"))
        val values = collectAll(repository.observeTask("1"))
        awaitLast(values) { it?.title == "Old title" }

        enqueue(200, taskJson("1", title = "New title"))
        repository.updateTask("1", TaskDraft(title = "New title"))
        awaitLast(values) { it?.title == "New title" }

        server.enqueue(MockResponse.Builder().code(204).build())
        repository.deleteTask("1")
        assertNull(awaitLast(values) { it == null })
    }

    @Test
    fun `a 404 on a write drops the task from open screens and still fails`() = runTest {
        enqueue(200, "[${taskJson("1")},${taskJson("2")}]")
        val lists = collectAll(repository.observeTasks())
        awaitLast(lists) { it.size == 2 }

        enqueue(404, """{"detail":"Task not found"}""")
        expectFailure<AppException.NotFound> { repository.setStatus("2", TaskStatus.DONE) }

        awaitLast(lists) { list -> list.map(Task::id) == listOf("1") }
    }

    @Test
    fun `a failed write leaves the cache unchanged`() = runTest {
        enqueue(200, taskJson("1", title = "Kept"))
        val values = collectAll(repository.observeTask("1"))
        awaitLast(values) { it?.title == "Kept" }

        enqueue(500)
        expectFailure<AppException.Server> { repository.updateTask("1", TaskDraft(title = "Lost")) }
        // A later write is a marker: once it shows, anything the failed write did would have shown too.
        enqueue(200, taskJson("1", title = "Kept", status = "done"))
        repository.setStatus("1", TaskStatus.DONE)
        awaitLast(values) { it?.status == TaskStatus.DONE }

        assertTrue(synchronized(values) { values.none { it?.title == "Lost" } })
    }

    @Test
    fun `deleting a task that's already gone succeeds and drops it from open screens`() = runTest {
        enqueue(200, "[${taskJson("1")},${taskJson("2")}]")
        val lists = collectAll(repository.observeTasks())
        awaitLast(lists) { it.size == 2 }

        // Deleted on another device, or an earlier delete that timed out but went through.
        enqueue(404, """{"detail":"Task not found"}""")
        repository.deleteTask("2")

        awaitLast(lists) { list -> list.map(Task::id) == listOf("1") }
    }

    @OptIn(ExperimentalCoroutinesApi::class)
    @Test
    fun `a save that changes nothing doesn't emit the list again`() = runTest {
        enqueue(200, "[${taskJson("1")},${taskJson("2")}]")
        // Unconfined, so each cache change reaches the collector before the write returns.
        val lists = collectAll(repository.observeTasks(), UnconfinedTestDispatcher(testScheduler))
        awaitLast(lists) { it.size == 2 }

        // Task 1 is already "todo": the save bumps the cache version but leaves the list as it was.
        enqueue(200, taskJson("1"))
        repository.setStatus("1", TaskStatus.TODO)
        // A later change is a marker: once it shows, a duplicate emission would have shown too.
        enqueue(200, taskJson("2", status = "done"))
        repository.setStatus("2", TaskStatus.DONE)
        awaitLast(lists) { list -> list.last().status == TaskStatus.DONE }

        assertEquals(2, synchronized(lists) { lists.size })
    }

    // --- Signing out forgets the cache ---

    @Test
    fun `signing out empties open screens`() = runTest {
        val session = InMemorySessionStore(SessionState.SignedIn(Session("token", User("u1", "ada@uni.edu", "Ada"))))
        backgroundScope.clearTasksOnSignOut(repository, session.state)
        enqueue(200, "[${taskJson("1")},${taskJson("2")}]")
        val lists = collectAll(repository.observeTasks())
        awaitLast(lists) { it.size == 2 }

        session.clear()

        awaitLast(lists) { it.isEmpty() }
    }

    @Test
    fun `a load still out when the cache is cleared is dropped`() = runTest {
        val firstGetArrived = CountDownLatch(1)
        val releaseStale = CountDownLatch(1)
        val gets = AtomicInteger()
        server.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse {
                val body = if (gets.getAndIncrement() == 0) {
                    firstGetArrived.countDown()
                    releaseStale.await(5, TimeUnit.SECONDS) // Held until the old account has signed out.
                    "[${taskJson("old-account-task")}]"
                } else {
                    return MockResponse.Builder().code(500).build() // Not expected: the old load must not be redone.
                }
                return MockResponse.Builder().code(200).addHeader("Content-Type", "application/json").body(body).build()
            }
        }

        val lists = collectAll(repository.observeTasks())
        withContext(Dispatchers.IO) { assertTrue(firstGetArrived.await(5, TimeUnit.SECONDS)) }
        repository.clear()
        releaseStale.countDown()

        // The old account's list never reaches the cache.
        assertEquals(emptyList<Task>(), awaitLast(lists) { true })
        assertEquals(1, server.requestCount)
    }

    @Test
    fun `a save still out when the cache is cleared doesn't reach the next session`() = runTest {
        val patchArrived = CountDownLatch(1)
        val releasePatch = CountDownLatch(1)
        server.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse {
                if (request.method != "PATCH") return MockResponse.Builder().code(404).build()
                patchArrived.countDown()
                releasePatch.await(5, TimeUnit.SECONDS) // Held until the old account has signed out.
                return MockResponse.Builder().code(200).addHeader("Content-Type", "application/json")
                    .body(taskJson("1", status = "done")).build()
            }
        }

        val save = backgroundScope.launch(Dispatchers.IO) { repository.setStatus("1", TaskStatus.DONE) }
        withContext(Dispatchers.IO) { assertTrue(patchArrived.await(5, TimeUnit.SECONDS)) }
        repository.clear()
        releasePatch.countDown()
        save.join()

        // The old account's task isn't cached (or fresh): the next account's screen asks the backend, which says 404.
        assertNull(repository.observeTask("1").first())
        assertEquals("PATCH", server.takeRequest().method)
        assertEquals("GET", server.takeRequest().method)
    }

    // --- A load that was already out when a save finished can't undo it ---

    /**
     * Serves [staleBody] for the first GET of [path] (a slow load), `done` for PATCH and `204` for DELETE.
     * [firstGetArrived] opens when the slow GET reaches the server, which holds its answer until the test
     * opens [releaseStale], so the order doesn't depend on timing. A second GET gets a `500`.
     */
    private fun slowStaleLoad(path: String, staleBody: String, firstGetArrived: CountDownLatch, releaseStale: CountDownLatch) {
        val gets = AtomicInteger()
        server.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse {
                val body = when {
                    request.method == "PATCH" -> taskJson("1", status = "done")
                    request.method == "DELETE" -> return MockResponse.Builder().code(204).build()
                    request.url.encodedPath != path -> return MockResponse.Builder().code(404).build()
                    gets.getAndIncrement() == 0 -> {
                        firstGetArrived.countDown()
                        releaseStale.await(5, TimeUnit.SECONDS) // Held until the save below has finished.
                        staleBody
                    }
                    else -> return MockResponse.Builder().code(500).build()
                }
                return MockResponse.Builder().code(200).addHeader("Content-Type", "application/json").body(body).build()
            }
        }
    }

    @Test
    fun `a list response older than a save doesn't undo it`() = runTest {
        val firstGetArrived = CountDownLatch(1)
        val releaseStale = CountDownLatch(1)
        slowStaleLoad("/api/v1/tasks", "[${taskJson("1")}]", firstGetArrived, releaseStale)

        val lists = collectAll(repository.observeTasks())
        withContext(Dispatchers.IO) { assertTrue(firstGetArrived.await(5, TimeUnit.SECONDS)) }
        repository.setStatus("1", TaskStatus.DONE)
        releaseStale.countDown()

        // The first list the screen sees already has the save, without loading the list again.
        assertEquals(TaskStatus.DONE, awaitLast(lists) { true }.single().status)
        assertEquals(2, server.requestCount)
    }

    @Test
    fun `a task response older than a save doesn't undo it`() = runTest {
        val firstGetArrived = CountDownLatch(1)
        val releaseStale = CountDownLatch(1)
        slowStaleLoad("/api/v1/tasks/1", taskJson("1"), firstGetArrived, releaseStale)

        val values = collectAll(repository.observeTask("1"))
        withContext(Dispatchers.IO) { assertTrue(firstGetArrived.await(5, TimeUnit.SECONDS)) }
        repository.setStatus("1", TaskStatus.DONE)
        releaseStale.countDown()

        assertEquals(TaskStatus.DONE, awaitLast(values) { true }?.status)
        assertEquals(2, server.requestCount)
    }

    @Test
    fun `a list response older than a delete doesn't bring the task back`() = runTest {
        val firstGetArrived = CountDownLatch(1)
        val releaseStale = CountDownLatch(1)
        slowStaleLoad("/api/v1/tasks", "[${taskJson("1")},${taskJson("2")}]", firstGetArrived, releaseStale)

        val lists = collectAll(repository.observeTasks())
        withContext(Dispatchers.IO) { assertTrue(firstGetArrived.await(5, TimeUnit.SECONDS)) }
        repository.deleteTask("2")
        releaseStale.countDown()

        assertEquals(listOf("1"), awaitLast(lists) { true }.map(Task::id))
    }

    // --- Fresh data is shared instead of loaded again ---

    @Test
    fun `two screens subscribing during one list load share it`() = runTest {
        val firstGetArrived = CountDownLatch(1)
        val releaseStale = CountDownLatch(1)
        slowStaleLoad("/api/v1/tasks", "[${taskJson("1")}]", firstGetArrived, releaseStale)

        val dashboard = collectAll(repository.observeTasks())
        withContext(Dispatchers.IO) { assertTrue(firstGetArrived.await(5, TimeUnit.SECONDS)) }
        val taskList = collectAll(repository.observeTasks())
        releaseStale.countDown()

        awaitLast(dashboard) { it.size == 1 }
        awaitLast(taskList) { it.size == 1 }
        assertEquals(1, server.requestCount)
    }

    @Test
    fun `a recently loaded list isn't loaded again, an older one is`() = runTest {
        enqueue(200, "[${taskJson("1")}]")
        repository.observeTasks().first()
        repository.observeTasks().first()
        assertEquals(1, server.requestCount)

        advancePastFreshTime()
        enqueue(200, "[${taskJson("1")},${taskJson("2")}]")

        assertEquals(2, repository.observeTasks().first().size)
        assertEquals(2, server.requestCount)
    }

    @Test
    fun `a failed list load isn't fresh, so the next screen loads again`() = runTest {
        enqueue(503)
        expectFailure<AppException.ServiceUnavailable> { repository.observeTasks().first() }

        enqueue(200, "[${taskJson("1")}]")

        assertEquals(1, repository.observeTasks().first().size)
        assertEquals(2, server.requestCount)
    }

    @Test
    fun `a task from a recent list opens without a request, an older one is loaded`() = runTest {
        enqueue(200, "[${taskJson("1", title = "From the list")},${taskJson("2")}]")
        repository.observeTasks().first()

        assertEquals("From the list", repository.observeTask("1").first()?.title)
        assertEquals("Task 2", repository.getTask("2")?.title)
        assertEquals(1, server.requestCount)

        advancePastFreshTime()
        enqueue(200, taskJson("1", title = "Changed on another device"))

        assertEquals("Changed on another device", repository.observeTask("1").first()?.title)
        assertEquals(2, server.requestCount)
    }

    @Test
    fun `a saved task opens without a request`() = runTest {
        enqueue(201, taskJson("7", title = "New"))
        repository.createTask(TaskDraft(title = "New"))

        assertEquals("New", repository.observeTask("7").first()?.title)
        assertEquals(1, server.requestCount)
    }

    @Test
    fun `after signing out nothing is fresh`() = runTest {
        enqueue(200, "[${taskJson("1")}]")
        repository.observeTasks().first()

        repository.clear()
        enqueue(200, "[${taskJson("2")}]")

        assertEquals(listOf("2"), repository.observeTasks().first().map(Task::id))
        assertEquals(2, server.requestCount)
    }

    @Test
    fun `createTask and updateTask send the estimate, and the saved task carries it`() = runTest {
        val saved = taskJson("1", title = "Essay").replace("\"status\"", "\"estimated_minutes\":90,\"status\"")
        enqueue(201, saved)
        enqueue(200, saved)

        val created = repository.createTask(TaskDraft(title = "Essay", estimatedMinutes = 90))
        repository.updateTask("1", TaskDraft(title = "Essay", estimatedMinutes = 90))

        assertEquals(90, created.estimatedMinutes)
        assertTrue(server.takeRequest().bodyText()!!.contains("\"estimated_minutes\":90"))
        assertTrue(server.takeRequest().bodyText()!!.contains("\"estimated_minutes\":90"))
    }
}
