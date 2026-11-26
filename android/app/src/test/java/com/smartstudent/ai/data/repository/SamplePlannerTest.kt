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
import kotlin.random.Random

class SamplePlannerTest {

    // Monday, 30 Nov 2026.
    private val monday = LocalDate.of(2026, 11, 30)
    private val week = StudyPlanRequest(startDate = monday, endDate = monday.plusDays(6))

    private fun task(
        id: String,
        priority: TaskPriority = TaskPriority.MEDIUM,
        dueAt: LocalDateTime? = null,
        status: TaskStatus = TaskStatus.TODO,
        estimatedMinutes: Int? = null,
    ) = Task(
        id = id, title = "Task $id", course = "", description = "", dueAt = dueAt, priority = priority, status = status,
        estimatedMinutes = estimatedMinutes,
    )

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

    @Test
    fun `the student's estimate is planned instead of the priority's guess, rounded up to 15 minutes`() {
        val result = plan(listOf(task("1", TaskPriority.HIGH, estimatedMinutes = 45), task("2", estimatedMinutes = 100)))

        assertEquals(45L, result.minutesFor("1"))
        // 100 → 105 minutes: 75 + 30, never 90 + 15.
        assertEquals(listOf(75L, 30L), result.sessions.filter { it.taskId == "2" }.map { it.minutes })
    }

    @Test
    fun `free times that touch still get a break between sessions`() {
        val slots = listOf(
            AvailabilitySlot(DayOfWeek.TUESDAY, LocalTime.of(9, 0), LocalTime.of(10, 30)),
            AvailabilitySlot(DayOfWeek.TUESDAY, LocalTime.of(10, 30), LocalTime.of(12, 0)),
            AvailabilitySlot(DayOfWeek.TUESDAY, LocalTime.of(12, 5), LocalTime.of(13, 30)),
        )
        val tuesday = monday.plusDays(1)

        val result = plan(listOf(task("1", estimatedMinutes = 360)), availability = slots)

        assertEquals(
            listOf(tuesday.atTime(9, 0) to tuesday.atTime(10, 30), tuesday.atTime(10, 45) to tuesday.atTime(12, 0), tuesday.atTime(12, 15) to tuesday.atTime(13, 30)),
            result.sessions.map { it.start to it.end },
        )
    }

    @Test
    fun `no session is shorter than 30 minutes and none leaves a 15 minute rest`() {
        val slots = listOf(
            AvailabilitySlot(DayOfWeek.MONDAY, LocalTime.of(18, 0), LocalTime.of(18, 45)),
            AvailabilitySlot(DayOfWeek.TUESDAY, LocalTime.of(18, 0), LocalTime.of(19, 0)),
        )

        val result = plan(listOf(task("1", TaskPriority.LOW)), availability = slots)

        assertEquals(listOf(30L, 30L), result.sessions.map { it.minutes })
        assertEquals(emptyList<Any>(), result.unscheduled)
    }

    @Test
    fun `random plans keep every rule`() {
        val random = Random(20261126)
        repeat(1500) {
            val now = monday.atTime(random.nextInt(6, 22), random.nextInt(60))
            val request = StudyPlanRequest(
                startDate = monday.plusDays(random.nextLong(0, 2)),
                endDate = monday.plusDays(random.nextLong(2, 13)),
                dailyStudyMinutes = listOf(null, 30, 45, 60, 120).random(random),
            )
            val slots = buildList {
                for (day in DayOfWeek.entries) {
                    var at = random.nextInt(6, 20) * 60
                    repeat(random.nextInt(0, 4)) {
                        val start = at + listOf(0, 5, 15, 30).random(random)
                        val end = start + listOf(15, 20, 40, 60, 95, 180).random(random)
                        if (end >= 24 * 60) return@repeat
                        add(AvailabilitySlot(day, LocalTime.of(start / 60, start % 60), LocalTime.of(end / 60, end % 60)))
                        at = end
                    }
                }
            }.takeIf { random.nextInt(5) > 0 }.orEmpty()
            val tasks = List(random.nextInt(1, 7)) { i ->
                task(
                    "$i",
                    priority = TaskPriority.entries.random(random),
                    dueAt = if (random.nextInt(5) == 0) null else now.plusMinutes(random.nextLong(-600, 14 * 24 * 60)),
                    estimatedMinutes = listOf(null, 15, 30, 45, 100, 105, 180, 600).random(random),
                )
            }

            val result = plan(tasks, request, slots, now)

            val byId = tasks.associateBy { it.id }
            result.sessions.zipWithNext().forEach { (first, second) ->
                assertTrue(!second.start.isBefore(first.end.plusMinutes(SamplePlanner.BREAK_MINUTES)))
            }
            result.sessions.forEach { session ->
                val owner = byId.getValue(session.taskId!!)
                assertTrue(session.minutes in 1..SamplePlanner.MAX_SESSION_MINUTES)
                assertTrue(!session.start.isBefore(now))
                assertTrue(owner.dueAt == null || !session.end.isAfter(owner.dueAt))
                val need = SamplePlanner.neededMinutes(owner)
                if (need >= SamplePlanner.MIN_SESSION_MINUTES) assertTrue(session.minutes >= SamplePlanner.MIN_SESSION_MINUTES)
                if (slots.isNotEmpty()) {
                    assertTrue(slots.any { it.day == session.start.dayOfWeek && !session.start.toLocalTime().isBefore(it.start) && !session.end.toLocalTime().isAfter(it.end) })
                }
            }
            request.dailyStudyMinutes?.let { cap ->
                assertTrue(result.sessions.groupBy { it.start.toLocalDate() }.values.all { day -> day.sumOf { it.minutes } <= cap })
            }
            tasks.forEach { task ->
                val planned = result.minutesFor(task.id)
                val need = SamplePlanner.neededMinutes(task)
                assertTrue(planned <= need)
                assertEquals(planned < need, result.unscheduled.any { it.taskId == task.id })
                if (planned in 1 until need) assertTrue(need - planned >= SamplePlanner.MIN_SESSION_MINUTES)
            }
        }
    }
}
