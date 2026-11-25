package com.smartstudent.ai.ui.chat

import com.smartstudent.ai.domain.model.ProposedTask
import com.smartstudent.ai.domain.model.TaskDraft
import com.smartstudent.ai.domain.model.toDraft
import com.smartstudent.ai.ui.common.UserMessage
import com.smartstudent.ai.ui.tasks.edit.TaskFormErrors
import com.smartstudent.ai.ui.tasks.edit.validateTaskDraft

/** One AI-proposed task in the review sheet, with the student's edits and decision. */
data class ProposalItem(
    val proposal: ProposedTask,
    val draft: TaskDraft = proposal.toDraft(),
    val accepted: Boolean = true,
) {
    val errors: TaskFormErrors get() = validateTaskDraft(draft)

    /** Accepted, but it can't be saved as it is (no title, or a field too long). */
    val needsFix: Boolean get() = accepted && errors.hasErrors
}

/**
 * The student reviewing the proposals of one assistant reply. Nothing is saved until they confirm,
 * and confirming is all or nothing (contract `tasks/proposals/confirm`).
 */
data class ProposalReview(
    /** The reply's [ChatEntry.key]. */
    val replyKey: String,
    val items: List<ProposalItem>,
    /** False while the sheet is closed; edits are kept so reopening it continues where the student left off. */
    val isOpen: Boolean = true,
    /** Index of the proposal being edited, or null while the list is shown. */
    val editing: Int? = null,
    val isConfirming: Boolean = false,
    val error: UserMessage? = null,
    /** The backend said the proposals expired (`410`); they can't be confirmed any more. */
    val expired: Boolean = false,
) {
    val acceptedCount: Int get() = items.count { it.accepted }

    /** The student can't change anything while confirming or after the proposals expired. */
    val isLocked: Boolean get() = isConfirming || expired

    val canConfirm: Boolean get() = acceptedCount > 0 && items.none { it.needsFix } && !isLocked
}

/** What became of a reply's proposals. Each reply's proposals can be confirmed once. */
sealed interface ProposalOutcome {
    data class Added(val count: Int) : ProposalOutcome
    data object Expired : ProposalOutcome
}
