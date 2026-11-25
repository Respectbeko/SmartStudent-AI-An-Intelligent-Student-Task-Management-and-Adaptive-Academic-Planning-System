package com.smartstudent.ai.data.remote

import com.smartstudent.ai.data.remote.dto.ChatSendResponse
import com.smartstudent.ai.data.remote.dto.CitationDto
import com.smartstudent.ai.data.remote.dto.ProposedTaskDto
import com.smartstudent.ai.domain.model.AssistantReply
import com.smartstudent.ai.domain.model.Citation
import com.smartstudent.ai.domain.model.ProposedTask
import java.time.ZoneId

/** The reply to `POST chat/messages`, with its conversation id. */
fun ChatSendResponse.toDomain(zone: ZoneId = ZoneId.systemDefault()): AssistantReply = AssistantReply(
    conversationId = conversationId,
    id = reply.id,
    text = reply.content,
    citations = reply.citations.map { it.toDomain() },
    proposedTasks = reply.proposedTasks.map { it.toDomain(zone) },
)

fun CitationDto.toDomain(): Citation = Citation(
    documentId = documentId,
    documentName = documentName,
    page = page,
    location = location?.takeIf { it.isNotBlank() },
    excerpt = excerpt,
)

/**
 * The deadline goes through [parseDeadline] like a task's: a date-only proposal uses `due_date` (v0.4) and
 * keeps its day across time zones, also when the AI sent only `due_date` and no `due_at`.
 */
fun ProposedTaskDto.toDomain(zone: ZoneId = ZoneId.systemDefault()): ProposedTask {
    val deadline = parseDeadline(dueAt, dueDate, dueDateOnly, zone)
    return ProposedTask(
        id = id,
        title = title,
        course = course.orEmpty(),
        description = description.orEmpty(),
        dueAt = deadline,
        dueDateOnly = deadline != null && dueDateOnly,
        priority = priority.toDomain(),
        evidence = evidence?.takeIf { it.isNotBlank() },
        category = category?.toDomain(),
    )
}
