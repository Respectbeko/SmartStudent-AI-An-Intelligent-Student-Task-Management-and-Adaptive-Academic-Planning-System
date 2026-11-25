package com.smartstudent.ai.data.repository

import com.smartstudent.ai.domain.model.AvailabilitySlot
import com.smartstudent.ai.domain.model.StudyPlanRequest
import com.smartstudent.ai.domain.model.Task
import com.smartstudent.ai.domain.model.TaskPriority
import com.smartstudent.ai.domain.model.TaskStatus
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.DayOfWeek
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.LocalTime

class SamplePlannerTest {

    // Monday, 30 Nov 2026.
    private val monday = LocalDate.of(2026, 11, 30)
    private val week = StudyPlanRequest(startDate = monday, endDate = monday.plusDays(6))

    private fun task(
        id: String,
        priority: TaskPriority = TaskPriority.MEDIUM,
        dueAt: LocalDateTime? = null,
        status: TaskStatus = TaskStatus.TODO,
    ) = Task(id = id, title = "Task $id", course = "", description = "", dueAt = dueAt, priority = priority, status = status)

    private fun plan(
        tasks: List<Task>,
        request: StudyPlanRequest = week,
        availability: List<AvailabilitySlot> = emptyList(),
        now: LocalDateTime = monday.atTime(8, 0),
    ): SamplePlanner.Result {
        var next = 1
        return SamplePlanner.plan(tasks, request, availability, now, newSessionId = { "s${next++}" })
    }

    private fun SamplePlanner.Result.minutesFor(taskId: String) = sessions.filter { it.taskId == taskId }.sumOf { it.minutes }

    @Test
    fun `the earliest deadline is planned first, in sessions of at most 90 minutes before the deadline`() {
        val deadline = monday.plusDays(1).atTime(17, 0)
        val urgent = task("1", TaskPriority.HIGH, dueAt = deadline)
        val later = task("2", TaskPriority.LOW, dueAt = monday.plusDays(3).atTime(23, 59))

        val result = plan(listOf(later, urgent))

        assertEquals(emptyList<Any>(), result.unscheduled)
        assertEquals(180L, result.minutesFor("1"))
        assertEquals(60L, result.minutesFor("2"))
        assertTrue(result.sessions.all { it.minutes <= SamplePlanner.MAX_SESSION_MINUTES })
        assertTrue(result.sessions.filter { it.taskId == "1" }.all { it.end <= deadline })
        // Default free time starts at 09:00, and the urgent task goes first.
        assertEquals(monday.atTime(9, 0), result.sessions.first().start)
        assertEquals("1", result.sessions.first().taskId)
        assertEquals(result.sessions.sortedBy { it.start }, result.sessions)
        // Every session is followed by a break, so none starts right when another ends.
        result.sessions.zipWithNext().forEach { (first, second) ->
            assertTrue(!second.start.isBefore(first.end.plusMinutes(SamplePlanner.BREAK_MINUTES)))
        }
    }

    @Test
    fun `the daily limit is kept, and what doesn't fit before the deadline is reported`() {
        val urgent = task("1", TaskPriority.HIGH, dueAt = monday.plusDays(1).atTime(17, 0))

        val result = plan(listOf(urgent), request = week.copy(dailyStudyMinutes = 60))

        assertEquals(120L, result.minutesFor("1"))
        assertTrue(result.sessions.groupBy { it.start.toLocalDate() }.values.all { day -> day.sumOf { it.minutes } <= 60 })
        val unscheduled = result.unscheduled.single()
        assertEquals("1", unscheduled.taskId)
        assertEquals("Needs about 1 h more than the free time before its deadline.", unscheduled.reason)
    }

    @Test
    fun `only the student's free times are used`() {
        // 90 min, a 15 min break, then the last 30 min: 18:00–20:15.
        val tuesdayEvening = AvailabilitySlot(DayOfWeek.TUESDAY, LocalTime.of(18, 0), LocalTime.of(20, 15))

        val result = plan(listOf(task("1")), availability = listOf(tuesdayEvening))

        assertEquals(120L, result.minutesFor("1"))
        assertTrue(result.sessions.all { it.start.dayOfWeek == DayOfWeek.TUESDAY && it.start.toLocalTime() >= LocalTime.of(18, 0) })
        assertTrue(result.sessions.all { it.end.toLocalTime() <= LocalTime.of(20, 15) })
    }

    @Test
    fun `today starts at the next quarter hour, not in the past`() {
        val result = plan(listOf(task("1", TaskPriority.LOW)), now = monday.atTime(10, 7))

        assertEquals(monday.atTime(10, 15), result.sessions.single().start)
    }

    @Test
    fun `done tasks are left out, and a task list limits the plan to those tasks`() {
        val tasks = listOf(task("1"), task("2"), task("3", status = TaskStatus.DONE))

        assertEquals(setOf("1", "2"), plan(tasks).sessions.map { it.taskId }.toSet())
        assertEquals(setOf("2"), plan(tasks, request = week.copy(taskIds = listOf("2", "3"))).sessions.map { it.taskId }.toSet())
    }

    @Test
    fun `a task whose deadline has passed is reported instead of planned`() {
        val overdue = task("1", dueAt = monday.minusDays(1).atTime(12, 0))

        val result = plan(listOf(overdue))

        assertEquals(emptyList<Any>(), result.sessions)
        assertEquals("Its deadline has already passed.", result.unscheduled.single().reason)
    }
}
