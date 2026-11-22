package com.smartstudent.ai.ui.tasks.edit

import com.smartstudent.ai.domain.model.TaskDraft

/** Field limits for the task form. The backend may enforce its own; its 422 message is shown then. */
object TaskFieldLimits {
    const val TITLE_MAX = 120
    const val COURSE_MAX = 40
    const val DESCRIPTION_MAX = 2_000

    /**
     * Typing stops at this length. It's far above every limit, so the "too long" error still shows,
     * but it keeps a huge paste from overflowing the saved state that survives process death.
     */
    const val INPUT_HARD_CAP = 10_000
}

/**
 * Cuts every text field to [TaskFieldLimits.INPUT_HARD_CAP]. Apply it to every edit of a draft,
 * wherever the draft is edited (task form, proposal review).
 */
fun TaskDraft.capInput(): TaskDraft {
    val cap = TaskFieldLimits.INPUT_HARD_CAP
    return if (title.length <= cap && course.length <= cap && description.length <= cap) {
        this
    } else {
        copy(title = title.take(cap), course = course.take(cap), description = description.take(cap))
    }
}

enum class TitleError { REQUIRED, TOO_LONG }

data class TaskFormErrors(
    val title: TitleError? = null,
    val courseTooLong: Boolean = false,
    val descriptionTooLong: Boolean = false,
) {
    val hasErrors: Boolean get() = title != null || courseTooLong || descriptionTooLong
}

/** Pure validation, unit-tested. Lengths count the trimmed text, because that's what is saved. */
fun validateTaskDraft(draft: TaskDraft): TaskFormErrors {
    val title = draft.title.trim()
    return TaskFormErrors(
        title = when {
            title.isEmpty() -> TitleError.REQUIRED
            title.length > TaskFieldLimits.TITLE_MAX -> TitleError.TOO_LONG
            else -> null
        },
        courseTooLong = draft.course.trim().length > TaskFieldLimits.COURSE_MAX,
        descriptionTooLong = draft.description.trim().length > TaskFieldLimits.DESCRIPTION_MAX,
    )
}
