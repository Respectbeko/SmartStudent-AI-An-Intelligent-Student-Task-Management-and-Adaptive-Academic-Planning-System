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

/** A date-only deadline goes through [parseDueAt] like a task's, so it keeps its day across time zones. */
fun ProposedTaskDto.toDomain(zone: ZoneId = ZoneId.systemDefault()): ProposedTask = ProposedTask(
    id = id,
    title = title,
    course = course.orEmpty(),
    description = description.orEmpty(),
    dueAt = dueAt?.let { parseDueAt(it, dueDateOnly, zone) },
    dueDateOnly = dueAt != null && dueDateOnly,
    priority = priority.toDomain(),
    evidence = evidence?.takeIf { it.isNotBlank() },
)
