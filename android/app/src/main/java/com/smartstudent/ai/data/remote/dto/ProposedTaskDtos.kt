package com.smartstudent.ai.data.remote.dto

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

// Contract v0.2/v0.3 proposal: the AI proposes tasks, and nothing is saved until the student confirms.
// The backend stores proposals for 24 h; each belongs to one student and can be confirmed once.
// See "AI-proposed tasks" in docs/api-contract.md.

/** A task the AI found in a chat message or a document. [id] is a proposal id, not a task id. */
@Serializable
data class ProposedTaskDto(
    val id: String,
    val title: String,
    val description: String? = null,
    val course: String? = null,
    /** Null when the source names no deadline. The AI never invents one. */
    @SerialName("due_at") val dueAt: String? = null,
    /** v0.3: the source named a date but no time. */
    @SerialName("due_date_only") val dueDateOnly: Boolean = false,
    /** v0.4: the date of a date-only deadline, "YYYY-MM-DD"; wins over [dueAt] when [dueDateOnly] is true. */
    @SerialName("due_date") val dueDate: String? = null,
    val priority: TaskPriorityDto = TaskPriorityDto.MEDIUM,
    /** v0.4: the AI's classification. Null when missing or unknown to this app version. */
    val category: TaskCategoryDto? = null,
    @SerialName("source_document_id") val sourceDocumentId: String? = null,
    /** The passage the AI based the proposal on, shown so the student can judge it. */
    val evidence: String? = null,
    /** v0.3: after this instant, confirming returns 410 Gone. */
    @SerialName("expires_at") val expiresAt: String? = null,
)

/** Body of `POST /tasks/extract`. Set exactly one of [documentId] or [text]. */
@Serializable
data class TaskExtractRequest(
    @SerialName("document_id") val documentId: String? = null,
    val text: String? = null,
)

@Serializable
data class TaskExtractResponse(
    @SerialName("proposed_tasks") val proposedTasks: List<ProposedTaskDto> = emptyList(),
    /** v0.4: student-readable notes from the extraction, e.g. "No date found for 2 items". */
    val warnings: List<String> = emptyList(),
)

/** One accepted proposal, with the student's edits applied. */
@Serializable
data class ConfirmedProposalDto(
    @SerialName("proposal_id") val proposalId: String,
    val title: String,
    val description: String? = null,
    val course: String? = null,
    /** v0.3: optional; a task can be saved without a deadline. */
    @SerialName("due_at") val dueAt: String? = null,
    @SerialName("due_date_only") val dueDateOnly: Boolean = false,
    @SerialName("due_date") val dueDate: String? = null,
    val priority: TaskPriorityDto = TaskPriorityDto.MEDIUM,
    /** v0.4: omitted when unknown; the backend then keeps the proposal's category. */
    val category: TaskCategoryDto? = null,
)

/**
 * Body of `POST /tasks/proposals/confirm`. Proposals left out are discarded. All or nothing: if any
 * proposal is unknown (404), already confirmed (409) or expired (410), no task is saved.
 */
@Serializable
data class ConfirmProposalsRequest(
    val tasks: List<ConfirmedProposalDto>,
)
