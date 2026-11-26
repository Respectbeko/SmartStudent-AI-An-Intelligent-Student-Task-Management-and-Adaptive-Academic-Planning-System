package com.smartstudent.ai.data.remote

import com.smartstudent.ai.data.remote.dto.AnswerDto
import com.smartstudent.ai.data.remote.dto.AnswerStatusDto
import com.smartstudent.ai.data.remote.dto.ChatMessageDto
import com.smartstudent.ai.data.remote.dto.ChatSendRequest
import com.smartstudent.ai.data.remote.dto.ConfirmProposalsRequest
import com.smartstudent.ai.data.remote.dto.ConfirmedProposalDto
import com.smartstudent.ai.data.remote.dto.DocumentDto
import com.smartstudent.ai.data.remote.dto.DocumentMimeTypes
import com.smartstudent.ai.data.remote.dto.JobDto
import com.smartstudent.ai.data.remote.dto.JobStatusDto
import com.smartstudent.ai.data.remote.dto.JobTypes
import com.smartstudent.ai.data.remote.dto.ProposedTaskDto
import com.smartstudent.ai.data.remote.dto.StudyPlanDto
import com.smartstudent.ai.data.remote.dto.TaskCategoryDto
import com.smartstudent.ai.data.remote.dto.TaskCreateRequest
import com.smartstudent.ai.data.remote.dto.TaskDto
import com.smartstudent.ai.data.remote.dto.TaskExtractRequest
import com.smartstudent.ai.data.remote.dto.TaskExtractResponse
import com.smartstudent.ai.data.remote.dto.TaskPriorityDto
import com.smartstudent.ai.data.remote.dto.TaskStatusDto
import com.smartstudent.ai.data.remote.dto.TaskUpdateRequest
import com.smartstudent.ai.data.remote.dto.parseApiErrorMessage
import com.smartstudent.ai.data.repository.sampleTasks
import com.smartstudent.ai.domain.model.TaskDeadlineOrder
import com.smartstudent.ai.domain.model.TaskStatus
import com.smartstudent.ai.domain.model.ConfirmedProposal
import com.smartstudent.ai.domain.model.TaskCategory
import com.smartstudent.ai.domain.model.TaskDraft
import com.smartstudent.ai.domain.model.toDraft
import com.smartstudent.ai.domain.model.TaskPriority
import kotlinx.serialization.descriptors.SerialDescriptor
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.encodeToJsonElement
import kotlinx.serialization.json.jsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.LocalTime
import java.time.ZoneId

/** Locks the JSON wire format documented in docs/api-contract.md. */
class ContractJsonTest {

    private val json = NetworkModule.json
    private val istanbul = ZoneId.of("Europe/Istanbul") // UTC+3, no DST

    @Test
    fun `task decodes from backend json, ignoring unknown fields`() {
        val body = """
            {
              "id": "7f3c",
              "title": "Lab report",
              "description": null,
              "course": "PHYS 102",
              "due_at": "2026-11-20T20:59:00Z",
              "priority": "high",
              "status": "in_progress",
              "created_at": "2026-11-01T10:00:00Z",
              "updated_at": "2026-11-02T10:00:00+00:00",
              "owner_id": "added-later-by-backend"
            }
        """.trimIndent()

        val task = json.decodeFromString<TaskDto>(body).toDomain(istanbul)

        assertEquals("Lab report", task.title)
        assertEquals("", task.description)
        assertEquals(LocalDateTime.of(2026, 11, 20, 23, 59), task.dueAt)
        assertEquals(TaskStatus.IN_PROGRESS, task.status)
    }

    @Test
    fun `unknown enum value falls back to default instead of crashing`() {
        val body = """{"id":"1","title":"t","due_at":"2026-11-20T10:00:00Z","priority":"urgent",
            "created_at":"2026-11-01T10:00:00Z","updated_at":"2026-11-01T10:00:00Z"}"""

        assertEquals(TaskPriorityDto.MEDIUM, json.decodeFromString<TaskDto>(body).priority)
    }

    @Test
    fun `patch body only contains changed fields`() {
        val encoded = json.encodeToString(TaskUpdateRequest(status = TaskStatusDto.DONE))

        assertEquals("""{"status":"done"}""", encoded)
    }

    @Test
    fun `confirm and update bodies carry the same task fields as create`() {
        fun names(descriptor: SerialDescriptor) = (0 until descriptor.elementsCount).map(descriptor::getElementName).toSet()
        val create = names(TaskCreateRequest.serializer().descriptor)

        // v0.5: the confirm endpoint doesn't take estimated_minutes.
        assertEquals(create - "estimated_minutes" + "proposal_id", names(ConfirmedProposalDto.serializer().descriptor))
        assertEquals(create + "status", names(TaskUpdateRequest.serializer().descriptor))
    }

    @Test
    fun `a confirmed proposal sends the same values as creating the task`() {
        val draft = TaskDraft(
            title = "Lab report",
            course = "PHYS 102",
            description = "Error analysis",
            dueDate = LocalDate.of(2026, 11, 20),
            dueTime = LocalTime.of(17, 0),
            priority = TaskPriority.HIGH,
        )

        val confirmed = json.encodeToJsonElement(ConfirmedProposal("pt1", draft).toDto(istanbul)).jsonObject
        val created = json.encodeToJsonElement(draft.toCreateRequest(istanbul)).jsonObject

        assertEquals(created, JsonObject(confirmed - "proposal_id"))
        // A timed deadline also clears any due_date left from an earlier date-only deadline (v0.4).
        assertEquals(JsonObject(created + ("due_date" to JsonNull) + ("estimated_minutes" to JsonNull)), draft.toPatchBody(istanbul))
    }

    @Test
    fun `v0_4 date-only deadline sends due_date on create, update and confirm`() {
        val draft = TaskDraft(title = "Essay", dueDate = LocalDate.of(2026, 12, 1), category = TaskCategory.ASSIGNMENT)

        val created = json.encodeToJsonElement(draft.toCreateRequest(istanbul)).jsonObject
        assertEquals(JsonPrimitive("2026-12-01"), created["due_date"])
        assertEquals(JsonPrimitive(true), created["due_date_only"])
        assertEquals(JsonPrimitive("2026-12-01T23:59:00+03:00"), created["due_at"])
        assertEquals(JsonPrimitive("assignment"), created["category"])

        assertEquals(JsonPrimitive("2026-12-01"), draft.toPatchBody(istanbul)["due_date"])
        val confirmed = json.encodeToJsonElement(ConfirmedProposal("pt1", draft).toDto(istanbul)).jsonObject
        assertEquals(created, JsonObject(confirmed - "proposal_id"))
    }

    @Test
    fun `v0_4 removing the deadline clears due_at and due_date`() {
        val body = TaskDraft(title = "Essay").toPatchBody(istanbul)

        assertEquals(JsonNull, body["due_at"])
        assertEquals(JsonNull, body["due_date"])
        assertEquals(JsonPrimitive(false), body["due_date_only"])
    }

    @Test
    fun `v0_4 due_date wins over due_at, so the day never shifts`() {
        // due_at says 23:59 in Istanbul; read in Hawaii (13 h behind) the old rule would give the day before.
        val body = """{"id":"10","title":"Essay","due_at":"2026-12-01T20:59:00Z","due_date_only":true,
            "due_date":"2026-12-01","created_at":"2026-11-01T10:00:00Z","updated_at":"2026-11-01T10:00:00Z"}"""

        val task = json.decodeFromString<TaskDto>(body).toDomain(ZoneId.of("Pacific/Honolulu"))

        assertEquals(LocalDateTime.of(2026, 12, 1, 23, 59), task.dueAt)
        assertTrue(task.dueDateOnly)
    }

    @Test
    fun `v0_4 category decodes, unknown or missing category is null and not sent back`() {
        fun decode(category: String) = json.decodeFromString<TaskDto>(
            """{"id":"1","title":"Midterm",$category"created_at":"2026-11-01T10:00:00Z","updated_at":"2026-11-01T10:00:00Z"}""",
        ).toDomain(istanbul)

        assertEquals(TaskCategory.EXAM, decode(""""category":"exam",""").category)
        assertNull(decode(""""category":"lab_session",""").category)
        val missing = decode("")
        assertNull(missing.category)
        assertFalse("category" in json.encodeToJsonElement(missing.toCreateRequest(istanbul)).jsonObject)
        assertFalse("category" in missing.toDraft().toPatchBody(istanbul))
    }

    @Test
    fun `v0_4 category wire values match the contract`() {
        assertEquals(
            listOf("assignment", "exam", "project", "quiz", "presentation", "other"),
            TaskCategoryDto.entries.map { json.encodeToString(it).trim('"') },
        )
        assertEquals(TaskCategory.entries.map { it.name }, TaskCategoryDto.entries.map { it.toDomain().name })
    }

    @Test
    fun `v0_4 proposal and extract response carry category, due_date and warnings`() {
        val response = json.decodeFromString<TaskExtractResponse>(
            """{"proposed_tasks":[{"id":"pt3","title":"Quiz 2","due_at":"2026-12-01T20:59:00Z","due_date_only":true,
               "due_date":"2026-12-01","category":"quiz","priority":"high"}],"warnings":["No date found for 1 item"]}""",
        )

        val proposal = response.proposedTasks.single()
        assertEquals("2026-12-01", proposal.dueDate)
        assertEquals(TaskCategoryDto.QUIZ, proposal.category)
        assertEquals(listOf("No date found for 1 item"), response.warnings)
        assertEquals(emptyList<String>(), json.decodeFromString<TaskExtractResponse>("""{"proposed_tasks":[]}""").warnings)
    }

    @Test
    fun `create request sends due date as UTC-offset instant`() {
        val task = sampleTasks(LocalDate.of(2026, 11, 20)).first()

        val request = task.toCreateRequest(istanbul)

        assertEquals("2026-11-20T23:59:00+03:00", request.dueAt)
        assertEquals(TaskPriorityDto.HIGH, request.priority)
    }

    @Test
    fun `v0_3 task without a deadline decodes and sorts last`() {
        val body = """{"id":"9","title":"Find a thesis topic","due_at":null,
            "created_at":"2026-11-01T10:00:00Z","updated_at":"2026-11-01T10:00:00Z"}"""

        val task = json.decodeFromString<TaskDto>(body).toDomain(istanbul)

        assertNull(task.dueAt)
        assertFalse(task.dueDateOnly)
        val ordered = (sampleTasks(LocalDate.of(2026, 11, 20)) + task).sortedWith(TaskDeadlineOrder)
        assertEquals("9", ordered.last().id)
    }

    @Test
    fun `v0_3 date-only deadline round-trips`() {
        val body = """{"id":"10","title":"Essay","due_at":"2026-12-01T20:59:00Z","due_date_only":true,
            "created_at":"2026-11-01T10:00:00Z","updated_at":"2026-11-01T10:00:00Z"}"""

        val task = json.decodeFromString<TaskDto>(body).toDomain(istanbul)

        assertEquals(LocalDateTime.of(2026, 12, 1, 23, 59), task.dueAt)
        assertTrue(task.dueDateOnly)
        val request = task.toCreateRequest(istanbul)
        assertEquals("2026-12-01T23:59:00+03:00", request.dueAt)
        assertTrue(request.dueDateOnly)
    }

    @Test
    fun `create request without a deadline sends only title and defaults`() {
        assertEquals(
            """{"title":"Find a thesis topic","due_date_only":false,"priority":"medium"}""",
            json.encodeToString(TaskCreateRequest(title = "Find a thesis topic")),
        )
    }

    @Test
    fun `status wire values match the contract`() {
        assertEquals(listOf("todo", "in_progress", "done"), TaskStatusDto.entries.map { it.wireValue })
    }

    @Test
    fun `insufficient evidence answer decodes without an answer`() {
        val answer = json.decodeFromString<AnswerDto>("""{"status":"insufficient_evidence","answer":null,"citations":[]}""")

        assertEquals(AnswerStatusDto.INSUFFICIENT_EVIDENCE, answer.status)
        assertNull(answer.answer)
    }

    @Test
    fun `v0_1 chat message without citations or proposals still decodes`() {
        val message = json.decodeFromString<ChatMessageDto>(
            """{"id":"m1","role":"assistant","content":"Hi","created_at":"2026-11-17T10:00:00Z"}""",
        )

        assertTrue(message.citations.isEmpty())
        assertTrue(message.proposedTasks.isEmpty())
    }

    @Test
    fun `chat reply carries citations and proposed tasks`() {
        val body = """
            {"id":"m2","role":"assistant","content":"Noted your lab report.","created_at":"2026-11-17T10:00:00Z",
             "citations":[{"document_id":"d2","document_name":"grades.xlsx","page":null,
                           "location":"Sheet 'Grades', rows 4-9","excerpt":"Lab 40%"}],
             "proposed_tasks":[{"id":"pt1","title":"Lab report","due_at":null,"priority":"high",
                                "evidence":"lab report due Friday"}]}
        """.trimIndent()

        val message = json.decodeFromString<ChatMessageDto>(body)

        val citation = message.citations.single()
        assertNull(citation.page)
        assertEquals("Sheet 'Grades', rows 4-9", citation.location)
        val proposal = message.proposedTasks.single()
        assertNull(proposal.dueAt)
        assertEquals(TaskPriorityDto.HIGH, proposal.priority)
    }

    @Test
    fun `v0_3 proposal carries date-only flag and expiry`() {
        val proposal = json.decodeFromString<ProposedTaskDto>(
            """{"id":"pt2","title":"Essay","due_at":"2026-12-01T20:59:00Z","due_date_only":true,
               "expires_at":"2026-11-21T10:00:00Z"}""",
        )

        assertTrue(proposal.dueDateOnly)
        assertEquals("2026-11-21T10:00:00Z", proposal.expiresAt)
    }

    @Test
    fun `v0_3 chat request sends document_ids only when restricted`() {
        assertEquals("""{"message":"Hi"}""", json.encodeToString(ChatSendRequest(message = "Hi")))
        assertEquals(
            """{"message":"Hi","conversation_id":"c1","document_ids":["d1","d2"]}""",
            json.encodeToString(ChatSendRequest(message = "Hi", conversationId = "c1", documentIds = listOf("d1", "d2"))),
        )
    }

    @Test
    fun `v0_4 chat request carries the client message id`() {
        assertEquals(
            """{"message":"Hi","client_message_id":"cm-1"}""",
            json.encodeToString(ChatSendRequest(message = "Hi", clientMessageId = "cm-1")),
        )
    }

    @Test
    fun `v0_3 job decodes while running and after success`() {
        val running = json.decodeFromString<JobDto>(
            """{"id":"j1","type":"study_plan_generation","status":"running","result_id":null,
               "error_message":null,"created_at":"2026-11-20T10:00:00Z","updated_at":"2026-11-20T10:00:05Z"}""",
        )
        assertEquals(JobStatusDto.RUNNING, running.status)
        assertEquals(JobTypes.STUDY_PLAN_GENERATION, running.type)
        assertNull(running.resultId)

        val done = json.decodeFromString<JobDto>(
            """{"id":"j1","type":"study_plan_generation","status":"succeeded","result_id":"p1",
               "created_at":"2026-11-20T10:00:00Z","updated_at":"2026-11-20T10:00:40Z"}""",
        )
        assertEquals("p1", done.resultId)
    }

    @Test
    fun `confirm proposals body omits nulls and always sends priority`() {
        val encoded = json.encodeToString(
            ConfirmProposalsRequest(
                listOf(ConfirmedProposalDto(proposalId = "pt1", title = "Lab report", dueAt = "2026-11-20T14:00:00Z")),
            ),
        )

        assertEquals(
            """{"tasks":[{"proposal_id":"pt1","title":"Lab report","due_at":"2026-11-20T14:00:00Z","due_date_only":false,"priority":"medium"}]}""",
            encoded,
        )
    }

    @Test
    fun `task extract request sends only the chosen source`() {
        assertEquals("""{"document_id":"d1"}""", json.encodeToString(TaskExtractRequest(documentId = "d1")))
    }

    @Test
    fun `document decodes content type and study plan decodes unscheduled tasks`() {
        val document = json.decodeFromString<DocumentDto>(
            """{"id":"d3","filename":"board.jpg","content_type":"image/jpeg","status":"ready",
               "page_count":null,"uploaded_at":"2026-11-17T10:00:00Z"}""",
        )
        assertEquals(DocumentMimeTypes.JPEG, document.contentType)

        val plan = json.decodeFromString<StudyPlanDto>(
            """{"id":"p1","status":"proposed","created_at":"2026-11-17T10:00:00Z","sessions":[],
               "unscheduled":[{"task_id":"t9","title":"History essay","reason":"Not enough time"}]}""",
        )
        assertEquals("t9", plan.unscheduled.single().taskId)
    }

    @Test
    fun `fastapi error bodies are turned into messages`() {
        assertEquals("Task not found", parseApiErrorMessage(json, """{"detail":"Task not found"}"""))
        assertEquals(
            "Field required\nString should have at least 1 character",
            parseApiErrorMessage(
                json,
                """{"detail":[{"loc":["body","due_at"],"msg":"Field required","type":"missing"},
                   {"loc":["body","title"],"msg":"String should have at least 1 character","type":"string_too_short"}]}""",
            ),
        )
        assertNull(parseApiErrorMessage(json, "<html>Bad gateway</html>"))
        assertNull(parseApiErrorMessage(json, null))
    }

    @Test
    fun `v0_5 estimated_minutes decodes, is sent on create and update, cleared with null, never sent on confirm`() {
        val base = """{"id":"1","title":"Essay","created_at":"2026-11-01T10:00:00Z","updated_at":"2026-11-01T10:00:00Z""""
        assertEquals(90, json.decodeFromString<TaskDto>("$base,\"estimated_minutes\":90}").toDomain(istanbul).estimatedMinutes)
        assertNull(json.decodeFromString<TaskDto>("$base,\"estimated_minutes\":null}").toDomain(istanbul).estimatedMinutes)
        assertNull(json.decodeFromString<TaskDto>("$base}").toDomain(istanbul).estimatedMinutes)

        val estimated = TaskDraft(title = "Essay", estimatedMinutes = 90)
        assertEquals(JsonPrimitive(90), json.encodeToJsonElement(estimated.toCreateRequest(istanbul)).jsonObject["estimated_minutes"])
        assertEquals(JsonPrimitive(90), estimated.toPatchBody(istanbul)["estimated_minutes"])
        val confirmed = json.encodeToJsonElement(ConfirmedProposal("pt1", estimated).toDto(istanbul)).jsonObject
        assertFalse("estimated_minutes" in confirmed)

        val notEstimated = TaskDraft(title = "Essay")
        assertFalse("estimated_minutes" in json.encodeToJsonElement(notEstimated.toCreateRequest(istanbul)).jsonObject)
        assertEquals(JsonNull, notEstimated.toPatchBody(istanbul)["estimated_minutes"])
    }
}
