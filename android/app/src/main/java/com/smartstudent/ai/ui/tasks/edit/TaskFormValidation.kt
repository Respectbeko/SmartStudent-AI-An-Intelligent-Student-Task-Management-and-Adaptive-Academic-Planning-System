package com.smartstudent.ai.ui.tasks.edit

import com.smartstudent.ai.domain.model.TaskDraft

/** Field limits for the task form. The backend may enforce its own; its 422 message is shown then. */
object TaskFieldLimits {
    const val TITLE_MAX = 120
    const val COURSE_MAX = 40
    const val DESCRIPTION_MAX = 2_000

    /** Contract v0.5 range for `estimated_minutes` (up to 24 hours). */
    const val ESTIMATE_MIN_MINUTES = 15
    const val ESTIMATE_MAX_MINUTES = 1_440

    /** Digits the estimate field accepts: enough for values above the maximum, so its error can show. */
    const val ESTIMATE_INPUT_DIGITS = 4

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

/**
 * Reads the estimate field: only ASCII digits are kept, at most [TaskFieldLimits.ESTIMATE_INPUT_DIGITS] of
 * them, so a paste like "90 min" gives 90. Empty means "not estimated".
 */
fun parseEstimateInput(text: String): Int? =
    text.filter { it in '0'..'9' }.take(TaskFieldLimits.ESTIMATE_INPUT_DIGITS).ifEmpty { null }?.toInt()

enum class TitleError { REQUIRED, TOO_LONG }

data class TaskFormErrors(
    val title: TitleError? = null,
    val courseTooLong: Boolean = false,
    val descriptionTooLong: Boolean = false,
    /** The estimate is set but outside 15–1440 minutes. */
    val estimateOutOfRange: Boolean = false,
) {
    val hasErrors: Boolean get() = title != null || courseTooLong || descriptionTooLong || estimateOutOfRange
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
        estimateOutOfRange = draft.estimatedMinutes
            ?.let { it !in TaskFieldLimits.ESTIMATE_MIN_MINUTES..TaskFieldLimits.ESTIMATE_MAX_MINUTES } ?: false,
    )
}
