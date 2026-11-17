package com.smartstudent.ai.data.remote

import com.smartstudent.ai.data.remote.dto.AnswerDto
import com.smartstudent.ai.data.remote.dto.AnswerStatusDto
import com.smartstudent.ai.data.remote.dto.ChatMessageDto
import com.smartstudent.ai.data.remote.dto.ConfirmProposalsRequest
import com.smartstudent.ai.data.remote.dto.ConfirmedProposalDto
import com.smartstudent.ai.data.remote.dto.DocumentDto
import com.smartstudent.ai.data.remote.dto.DocumentMimeTypes
import com.smartstudent.ai.data.remote.dto.StudyPlanDto
import com.smartstudent.ai.data.remote.dto.TaskDto
import com.smartstudent.ai.data.remote.dto.TaskExtractRequest
import com.smartstudent.ai.data.remote.dto.TaskPriorityDto
import com.smartstudent.ai.data.remote.dto.TaskStatusDto
import com.smartstudent.ai.data.remote.dto.TaskUpdateRequest
import com.smartstudent.ai.data.remote.dto.parseApiErrorMessage
import com.smartstudent.ai.data.repository.sampleTasks
import com.smartstudent.ai.domain.model.TaskStatus
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.LocalDate
import java.time.LocalDateTime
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
    fun `create request sends due date as UTC-offset instant`() {
        val task = sampleTasks(LocalDate.of(2026, 11, 20)).first()

        val request = task.toCreateRequest(istanbul)

        assertEquals("2026-11-20T23:59:00+03:00", request.dueAt)
        assertEquals(TaskPriorityDto.HIGH, request.priority)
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
    fun `confirm proposals body omits nulls and always sends priority`() {
        val encoded = json.encodeToString(
            ConfirmProposalsRequest(
                listOf(ConfirmedProposalDto(proposalId = "pt1", title = "Lab report", dueAt = "2026-11-20T14:00:00Z")),
            ),
        )

        assertEquals(
            """{"tasks":[{"proposal_id":"pt1","title":"Lab report","due_at":"2026-11-20T14:00:00Z","priority":"medium"}]}""",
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
}
