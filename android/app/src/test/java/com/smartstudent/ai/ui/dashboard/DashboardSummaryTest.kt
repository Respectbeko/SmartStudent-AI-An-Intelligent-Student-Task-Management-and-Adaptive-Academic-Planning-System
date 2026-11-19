package com.smartstudent.ai.ui.dashboard

import com.smartstudent.ai.data.repository.sampleTasks
import org.junit.Assert.assertEquals
import org.junit.Test
import java.time.LocalDate

class DashboardSummaryTest {

    private val today = LocalDate.of(2026, 1, 15)
    private val now = today.atTime(12, 0)

    @Test
    fun `counts due today, overdue and completed`() {
        val summary = summarize(sampleTasks(today), now)

        assertEquals(1, summary.dueToday) // problem set due 23:59 today
        assertEquals(1, summary.overdue) // lab report due yesterday, still open
        assertEquals(1, summary.completed) // essay outline
    }

    @Test
    fun `upcoming lists open, not-yet-due tasks by due date`() {
        val summary = summarize(sampleTasks(today), now, upcomingLimit = 3)

        assertEquals(listOf("1", "2", "3"), summary.upcoming.map { it.id })
    }

    @Test
    fun `tasks without a deadline are never overdue, due today or upcoming`() {
        val noDeadline = sampleTasks(today).first().copy(id = "nd", dueAt = null)

        val summary = summarize(listOf(noDeadline), now)

        assertEquals(DashboardSummary(dueToday = 0, overdue = 0, completed = 0, upcoming = emptyList()), summary)
    }

    @Test
    fun `date-only task due today is not overdue before the end of the day`() {
        val dateOnly = sampleTasks(today).first().copy(dueAt = today.atTime(23, 59), dueDateOnly = true)

        val summary = summarize(listOf(dateOnly), now)

        assertEquals(1, summary.dueToday)
        assertEquals(0, summary.overdue)
    }
}
