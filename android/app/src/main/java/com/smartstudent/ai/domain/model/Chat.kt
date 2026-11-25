package com.smartstudent.ai.domain.model

import java.time.LocalDateTime

enum class ChatRole { USER, ASSISTANT }

/** A source an assistant reply relies on (contract v0.2 `Citation`). */
data class Citation(
    val documentId: String,
    val documentName: String,
    /** 1-based page for PDF/DOCX; null when pages don't apply. */
    val page: Int? = null,
    /** Readable position when [page] doesn't apply, e.g. "Sheet 'Grades', rows 4–9". */
    val location: String? = null,
    val excerpt: String,
)

/**
 * A task the AI found, waiting for the student's decision. [id] is a proposal id, not a task id.
 * Nothing is saved until the student confirms it.
 */
data class ProposedTask(
    val id: String,
    val title: String,
    val course: String = "",
    val description: String = "",
    /** Null when the source names no deadline; the student must then pick one or leave it empty. */
    val dueAt: LocalDateTime? = null,
    val dueDateOnly: Boolean = false,
    val priority: TaskPriority = TaskPriority.MEDIUM,
    /** The passage the AI based the proposal on. */
    val evidence: String? = null,
    /** Contract v0.4: the AI's classification, kept when the student confirms. */
    val category: TaskCategory? = null,
)

/** An assistant reply from the backend chat endpoint. */
data class AssistantReply(
    val conversationId: String,
    val id: String,
    val text: String,
    val citations: List<Citation> = emptyList(),
    val proposedTasks: List<ProposedTask> = emptyList(),
)

/** The proposal as an editable draft, so the student can change it before confirming. */
fun ProposedTask.toDraft(): TaskDraft = TaskDraft(
    title = title,
    course = course,
    description = description,
    dueDate = dueAt?.toLocalDate(),
    dueTime = if (dueAt == null || dueDateOnly) null else dueAt.toLocalTime(),
    priority = priority,
    category = category,
)

/** A proposal the student accepted, with their edits applied (contract `ConfirmedProposal`). */
data class ConfirmedProposal(val proposalId: String, val draft: TaskDraft)
