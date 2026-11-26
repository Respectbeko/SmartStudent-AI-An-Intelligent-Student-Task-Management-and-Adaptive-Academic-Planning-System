package com.smartstudent.ai.ui.tasks.edit

import com.smartstudent.ai.data.repository.sampleTasks
import com.smartstudent.ai.domain.model.TaskDraft
import com.smartstudent.ai.domain.model.toDraft
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.LocalDate
import java.time.LocalTime

class TaskFormValidationTest {

    @Test
    fun `valid draft has no errors`() {
        assertFalse(validateTaskDraft(TaskDraft(title = "Essay")).hasErrors)
    }

    @Test
    fun `blank title is required`() {
        assertEquals(TitleError.REQUIRED, validateTaskDraft(TaskDraft(title = "   ")).title)
    }

    @Test
    fun `limits apply to trimmed text`() {
        val atLimit = "a".repeat(TaskFieldLimits.TITLE_MAX)
        assertNull(validateTaskDraft(TaskDraft(title = "  $atLimit  ")).title)
        assertEquals(TitleError.TOO_LONG, validateTaskDraft(TaskDraft(title = atLimit + "a")).title)
    }

    @Test
    fun `course and description limits`() {
        val errors = validateTaskDraft(
            TaskDraft(
                title = "Essay",
                course = "c".repeat(TaskFieldLimits.COURSE_MAX + 1),
                description = "d".repeat(TaskFieldLimits.DESCRIPTION_MAX + 1),
            ),
        )
        assertTrue(errors.courseTooLong)
        assertTrue(errors.descriptionTooLong)
        assertTrue(errors.hasErrors)
    }

    @Test
    fun `draft deadline maps to dueAt and dueDateOnly`() {
        val date = LocalDate.of(2026, 12, 1)
        assertNull(TaskDraft(title = "x").dueAt)
        assertFalse(TaskDraft(title = "x", dueTime = LocalTime.NOON).dueDateOnly)

        val dateOnly = TaskDraft(title = "x", dueDate = date)
        assertEquals(date.atTime(23, 59), dateOnly.dueAt)
        assertTrue(dateOnly.dueDateOnly)

        val timed = TaskDraft(title = "x", dueDate = date, dueTime = LocalTime.of(14, 0))
        assertEquals(date.atTime(14, 0), timed.dueAt)
        assertFalse(timed.dueDateOnly)
    }

    @Test
    fun `task to draft keeps the deadline kind`() {
        val task = sampleTasks(LocalDate.of(2026, 1, 15)).first { it.id == "2" }
        val draft = task.toDraft()
        assertEquals(task.dueAt, draft.dueAt)
        assertEquals(LocalTime.of(9, 0), draft.dueTime)

        val dateOnly = task.copy(dueAt = task.dueAt!!.toLocalDate().atTime(23, 59), dueDateOnly = true).toDraft()
        assertNull(dateOnly.dueTime)
        assertTrue(dateOnly.dueDateOnly)

        val none = task.copy(dueAt = null).toDraft()
        assertNull(none.dueDate)
        assertNull(none.dueTime)
    }

    @Test
    fun `capInput cuts every text field to the hard cap and leaves short drafts alone`() {
        val cap = TaskFieldLimits.INPUT_HARD_CAP
        val huge = "x".repeat(cap + 500)
        val capped = TaskDraft(title = huge, course = huge, description = huge).capInput()

        assertEquals(cap, capped.title.length)
        assertEquals(cap, capped.course.length)
        assertEquals(cap, capped.description.length)

        val short = TaskDraft(title = "Essay", description = "x".repeat(cap))
        assertTrue(short.capInput() === short)
    }

    @Test
    fun `estimate is optional and must be 15 to 1440 minutes`() {
        fun outOfRange(minutes: Int?) = validateTaskDraft(TaskDraft(title = "Essay", estimatedMinutes = minutes)).estimateOutOfRange
        assertFalse(outOfRange(null))
        assertFalse(outOfRange(TaskFieldLimits.ESTIMATE_MIN_MINUTES))
        assertFalse(outOfRange(TaskFieldLimits.ESTIMATE_MAX_MINUTES))
        assertTrue(outOfRange(TaskFieldLimits.ESTIMATE_MIN_MINUTES - 1))
        assertTrue(outOfRange(TaskFieldLimits.ESTIMATE_MAX_MINUTES + 1))
        assertTrue(validateTaskDraft(TaskDraft(title = "Essay", estimatedMinutes = 0)).hasErrors)
    }

    @Test
    fun `estimate input keeps only ASCII digits, at most four`() {
        assertNull(parseEstimateInput(""))
        assertNull(parseEstimateInput("min"))
        assertEquals(90, parseEstimateInput("90 min"))
        assertEquals(90, parseEstimateInput("090"))
        assertEquals(1234, parseEstimateInput("12345"))
        assertEquals(5, parseEstimateInput("-5"))
        assertNull(parseEstimateInput("\u0669\u0660")) // Arabic-Indic digits are ignored, not misread
    }
}
