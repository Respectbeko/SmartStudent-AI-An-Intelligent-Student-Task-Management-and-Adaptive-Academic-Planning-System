package com.smartstudent.ai.data.remote

import com.smartstudent.ai.data.remote.dto.AnswerDto
import com.smartstudent.ai.data.remote.dto.AnswerStatusDto
import com.smartstudent.ai.data.remote.dto.TaskDto
import com.smartstudent.ai.data.remote.dto.TaskPriorityDto
import com.smartstudent.ai.data.remote.dto.TaskStatusDto
import com.smartstudent.ai.data.remote.dto.TaskUpdateRequest
import com.smartstudent.ai.data.remote.dto.parseApiErrorMessage
import com.smartstudent.ai.data.repository.sampleTasks
import com.smartstudent.ai.domain.model.TaskStatus
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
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
