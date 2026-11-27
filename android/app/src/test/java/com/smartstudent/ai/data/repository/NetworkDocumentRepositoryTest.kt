package com.smartstudent.ai.data.repository

import com.smartstudent.ai.data.AppException
import com.smartstudent.ai.data.remote.NetworkModule
import com.smartstudent.ai.domain.model.AcademicAnswer
import com.smartstudent.ai.domain.model.DocumentKind
import com.smartstudent.ai.domain.model.DocumentMimeTypes
import com.smartstudent.ai.domain.model.DocumentStatus
import com.smartstudent.ai.domain.model.DocumentUpload
import kotlinx.coroutines.test.runTest
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import retrofit2.create
import java.io.ByteArrayInputStream
import java.time.LocalDateTime
import java.time.ZoneId

/** NetworkDocumentRepository and NetworkAcademicAssistantRepository against a mock backend. */
class NetworkDocumentRepositoryTest {

    private val server = MockWebServer()
    private val zone: ZoneId = ZoneId.of("Europe/Istanbul") // UTC+3 all year
    private lateinit var documents: NetworkDocumentRepository
    private lateinit var assistant: NetworkAcademicAssistantRepository

    @Before
    fun setUp() {
        server.start()
        val retrofit = NetworkModule.createRetrofit(
            baseUrl = server.url("/api/v1/").toString(),
            tokenProvider = { "test-token" },
            enableLogging = false,
            zoneProvider = { zone },
        )
        documents = NetworkDocumentRepository(retrofit.create(), zoneProvider = { zone })
        assistant = NetworkAcademicAssistantRepository(retrofit.create())
    }

    @After
    fun tearDown() = server.close()

    private fun enqueue(code: Int, body: String = "") = server.enqueue(
        MockResponse.Builder().code(code).addHeader("Content-Type", "application/json").body(body).build(),
    )

    private fun document(id: String, status: String = "ready", uploadedAt: String = "2026-11-27T10:00:00Z", extra: String = "") =
        """{"id":"$id","filename":"$id.pdf","content_type":"application/pdf","status":"$status","uploaded_at":"$uploadedAt"$extra}"""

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

    private val bytes = "%PDF-1.7 notes".toByteArray()
    private fun upload(name: String = "OS lecture 7.pdf") = DocumentUpload(name, DocumentMimeTypes.PDF, bytes.size.toLong()) { ByteArrayInputStream(bytes) }

    @Test
    fun `list maps documents newest first in local time`() = runTest {
        enqueue(
            200,
            "[" + document("d1", uploadedAt = "2026-11-26T09:00:00Z") + "," +
                document("d2", status = "processing", uploadedAt = "2026-11-27T09:00:00Z", extra = ""","page_count":0""") + "," +
                """{"id":"d3","filename":"board.jpg","content_type":"image/jpeg","status":"failed","error_message":"Too large.","page_count":12,"uploaded_at":"2026-11-25T09:00:00Z"}""" +
                "]",
        )

        val list = documents.getDocuments()

        val request = server.takeRequest()
        assertEquals("GET", request.method)
        assertEquals("/api/v1/documents", request.target)
        assertEquals("Bearer test-token", request.headers["Authorization"])
        assertEquals(listOf("d2", "d1", "d3"), list.map { it.id })
        assertEquals(LocalDateTime.of(2026, 11, 27, 12, 0), list[0].uploadedAt)
        assertEquals(DocumentStatus.PROCESSING, list[0].status)
        assertNull("0 pages means unknown", list[0].pageCount)
        assertEquals(DocumentKind.IMAGE, list[2].kind)
        assertEquals(DocumentStatus.FAILED, list[2].status)
        assertEquals("Too large.", list[2].errorMessage)
    }

    @Test
    fun `an unknown status marks only that document, a blank id breaks the contract`() = runTest {
        enqueue(200, "[" + document("d1", status = "archived") + "," + document("d2") + "]")
        val list = documents.getDocuments()
        assertEquals(listOf(DocumentStatus.UNKNOWN, DocumentStatus.READY), list.map { it.status })

        enqueue(200, "[" + document("") + "]")
        expectFailure<AppException.Server> { documents.getDocuments() }
    }

    @Test
    fun `get document maps 404 to NotFound`() = runTest {
        enqueue(200, document("d1", status = "processing"))
        assertEquals(DocumentStatus.PROCESSING, documents.getDocument("d1").status)
        assertEquals("/api/v1/documents/d1", server.takeRequest().target)

        enqueue(404, """{"detail":"Not found"}""")
        expectFailure<AppException.NotFound> { documents.getDocument("d9") }
    }

    @Test
    fun `upload sends one multipart part named file with the type and filename`() = runTest {
        enqueue(202, document("d7", status = "processing"))

        val created = documents.upload(upload())

        assertEquals("d7", created.id)
        val request = server.takeRequest()
        assertEquals("POST", request.method)
        assertEquals("/api/v1/documents", request.target)
        assertTrue(request.headers["Content-Type"]!!.startsWith("multipart/form-data; boundary="))
        val body = request.body!!.utf8()
        assertTrue(body, body.contains("""Content-Disposition: form-data; name="file"; filename="OS lecture 7.pdf""""))
        assertTrue(body, body.contains("Content-Type: application/pdf"))
        assertTrue(body, body.contains("%PDF-1.7 notes"))
        assertEquals("one part only", 1, Regex("Content-Disposition").findAll(body).count())
    }

    @Test
    fun `upload refusals keep their status codes and texts`() = runTest {
        enqueue(413, """{"detail":"The file is larger than 10 MB."}""")
        assertEquals(413, expectFailure<AppException.Server> { documents.upload(upload()) }.code)

        enqueue(415, """{"detail":"Unsupported file type."}""")
        assertEquals(415, expectFailure<AppException.Server> { documents.upload(upload()) }.code)

        enqueue(409, """{"detail":"You have 50 documents. Delete one to upload another."}""")
        assertEquals(
            "You have 50 documents. Delete one to upload another.",
            expectFailure<AppException.Conflict> { documents.upload(upload()) }.userMessage,
        )
    }

    @Test
    fun `a file that can't be read fails the upload as a network error instead of crashing`() = runTest {
        // OkHttp reports any failure to the call, but rethrows a non-IOException on its own thread, which crashes an app.
        val uncaught = java.util.concurrent.CopyOnWriteArrayList<Throwable>()
        val previous = Thread.getDefaultUncaughtExceptionHandler()
        Thread.setDefaultUncaughtExceptionHandler { _, e -> uncaught += e }
        try {
            val revoked = DocumentUpload("notes.pdf", DocumentMimeTypes.PDF, 10) { throw SecurityException("permission revoked") }
            expectFailure<AppException.Network> { documents.upload(revoked) }
            // Access can also go while the file is being read.
            val revokedWhileReading = DocumentUpload("notes.pdf", DocumentMimeTypes.PDF, 10) {
                object : java.io.InputStream() {
                    override fun read(): Int = throw SecurityException("permission revoked")
                }
            }
            expectFailure<AppException.Network> { documents.upload(revokedWhileReading) }
            Thread.sleep(300) // the rethrow follows the callback on OkHttp's thread
        } finally {
            Thread.setDefaultUncaughtExceptionHandler(previous)
        }
        assertTrue("uncaught on OkHttp's thread: $uncaught", uncaught.isEmpty())
    }

    @Test
    fun `a file larger than its reported size still uploads in full`() = runTest {
        enqueue(202, document("d7", status = "processing"))

        // The provider said 3 bytes; the file has more.
        documents.upload(DocumentUpload("notes.pdf", DocumentMimeTypes.PDF, 3) { ByteArrayInputStream(bytes) })

        assertTrue(server.takeRequest().body!!.utf8().contains("%PDF-1.7 notes"))
    }

    @Test
    fun `upload reads the file once, also with debug logging`() = runTest {
        val logging = NetworkModule.createRetrofit(server.url("/api/v1/").toString(), { "test-token" }, enableLogging = true)
        val repository = NetworkDocumentRepository(logging.create(), zoneProvider = { zone })
        enqueue(202, document("d7", status = "processing"))
        var opens = 0

        repository.upload(DocumentUpload("notes.pdf", DocumentMimeTypes.PDF, bytes.size.toLong()) { opens++; ByteArrayInputStream(bytes) })

        assertEquals("the logger mustn't read a second copy into memory", 1, opens)
    }

    @Test
    fun `delete succeeds on 204 and on 404`() = runTest {
        enqueue(204)
        enqueue(404, """{"detail":"Not found"}""")

        documents.deleteDocument("d1")
        documents.deleteDocument("d1")

        val request = server.takeRequest()
        assertEquals("DELETE", request.method)
        assertEquals("/api/v1/documents/d1", request.target)
    }

    @Test
    fun `delete reports other failures`() = runTest {
        enqueue(500, """{"detail":"Database unavailable"}""")
        assertEquals("Database unavailable", expectFailure<AppException.Server> { documents.deleteDocument("d1") }.userMessage)
    }

    @Test
    fun `ask sends document ids only when restricted`() = runTest {
        enqueue(200, """{"status":"insufficient_evidence","answer":null,"citations":[]}""")
        enqueue(200, """{"status":"insufficient_evidence","answer":null,"citations":[]}""")

        assistant.ask("What is paging?", null)
        assistant.ask("What is paging?", listOf("d1", "d2"))

        val first = server.takeRequest()
        assertEquals("POST", first.method)
        assertEquals("/api/v1/assistant/ask", first.target)
        assertEquals("""{"question":"What is paging?"}""", first.body?.utf8())
        assertEquals("""{"question":"What is paging?","document_ids":["d1","d2"]}""", server.takeRequest().body?.utf8())
    }

    @Test
    fun `answers map with their citations`() = runTest {
        enqueue(
            200,
            """{"status":"answered","answer":" Each process gets a time quantum. ","citations":[
               {"document_id":"d1","document_name":"os.pdf","page":12,"location":"","excerpt":"Each process gets…"}]}""",
        )

        val answer = assistant.ask("Round robin?", null) as AcademicAnswer.Answered

        assertEquals("Each process gets a time quantum.", answer.text)
        val citation = answer.citations.single()
        assertEquals(12, citation.page)
        assertNull("blank location counts as none", citation.location)
    }

    @Test
    fun `an answered status without text is insufficient evidence`() = runTest {
        enqueue(200, """{"status":"answered","answer":"  ","citations":[]}""")
        assertEquals(AcademicAnswer.InsufficientEvidence, assistant.ask("Q", null))
    }

    @Test
    fun `ask errors are translated`() = runTest {
        enqueue(503, """{"detail":"The assistant isn't available right now."}""")
        assertEquals("The assistant isn't available right now.", expectFailure<AppException.ServiceUnavailable> { assistant.ask("Q", null) }.userMessage)

        enqueue(409, """{"detail":"Document not ready"}""")
        expectFailure<AppException.Conflict> { assistant.ask("Q", listOf("d1")) }

        enqueue(404, """{"detail":"Not found"}""")
        expectFailure<AppException.NotFound> { assistant.ask("Q", listOf("d1")) }
    }
}
