package com.smartstudent.ai.data.repository

import com.smartstudent.ai.domain.model.AvailabilitySlot
import com.smartstudent.ai.domain.model.DEFAULT_STUDY_DAY_END
import com.smartstudent.ai.domain.model.DEFAULT_STUDY_DAY_START
import com.smartstudent.ai.domain.model.StudyPlanRequest
import com.smartstudent.ai.domain.model.StudySession
import com.smartstudent.ai.domain.model.Task
import com.smartstudent.ai.domain.model.TaskPriority
import com.smartstudent.ai.domain.model.TaskStatus
import com.smartstudent.ai.domain.model.UnscheduledTask
import java.time.Duration
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter
import java.util.Locale

/**
 * A simple deterministic scheduler for [FakeStudyPlanRepository], so the study-plan screens can be used without the
 * backend. It isn't the AI planner, but it keeps the backend's rules (`backend/app/planner.py`): it walks through
 * the free times in time order and gives each stretch to the first task that still needs time (earliest deadline
 * first, then priority), and reports what didn't fit. The real plan comes from the backend.
 */
internal object SamplePlanner {
    /** Rough study time per task, by priority, when the student gave no estimate. */
    fun fallbackMinutes(priority: TaskPriority): Long = when (priority) {
        TaskPriority.HIGH -> 180
        TaskPriority.MEDIUM -> 120
        TaskPriority.LOW -> 60
    }

    /** The student's own estimate, else the priority's fallback; rounded up to [MINUTES_STEP], like the backend. */
    fun neededMinutes(task: Task): Long {
        val minutes = task.estimatedMinutes?.toLong() ?: fallbackMinutes(task.priority)
        return (minutes + MINUTES_STEP - 1) / MINUTES_STEP * MINUTES_STEP
    }

    const val MAX_SESSION_MINUTES = 90L

    /** No session is shorter than this, unless the whole task needs less, and none leaves less than this behind. */
    const val MIN_SESSION_MINUTES = 30L

    /** A break after every session, also when the next free time starts right away. */
    const val BREAK_MINUTES = 15L

    private const val MINUTES_STEP = 15L

    data class Result(val sessions: List<StudySession>, val unscheduled: List<UnscheduledTask>)

    fun plan(
        tasks: List<Task>,
        request: StudyPlanRequest,
        availability: List<AvailabilitySlot>,
        now: LocalDateTime,
        newSessionId: () -> String,
    ): Result {
        val wanted = request.taskIds?.toSet()
        val order = tasks
            .filter { it.status != TaskStatus.DONE && (wanted == null || it.id in wanted) }
            .sortedWith(compareBy<Task, LocalDateTime?>(nullsLast()) { it.dueAt }.thenByDescending { it.priority })
        val need = order.associate { it.id to neededMinutes(it) }
        val remaining = need.toMutableMap()
        val used = mutableMapOf<LocalDate, Long>()
        val dailyCap = request.dailyStudyMinutes?.toLong()

        val sessions = mutableListOf<StudySession>()
        // The end of the last session plus its break: the next session never starts before it.
        var restedAt: LocalDateTime? = null
        for ((day, stretchStart, stretchEnd) in freeTime(request, availability, now)) {
            var cursor = restedAt?.let { maxOf(it, stretchStart) } ?: stretchStart
            while (cursor < stretchEnd) {
                val leftToday = dailyCap?.let { it - used.getOrDefault(day, 0) } ?: Long.MAX_VALUE
                var chosen: Pair<Task, Long>? = null
                for (task in order) {
                    val left = remaining.getValue(task.id)
                    if (left <= 0) continue
                    // A task whose deadline has passed gets no time: its end is before the cursor.
                    val end = task.dueAt?.let { minOf(it, stretchEnd) } ?: stretchEnd
                    val length = sessionLength(left, minOf(Duration.between(cursor, end).toMinutes(), leftToday))
                    if (length > 0) {
                        chosen = task to length
                        break
                    }
                }
                val (task, length) = chosen ?: break
                val sessionEnd = cursor.plusMinutes(length)
                sessions += StudySession(
                    id = newSessionId(),
                    taskId = task.id,
                    title = task.title,
                    start = cursor,
                    end = sessionEnd,
                    rationale = rationale(task),
                )
                remaining[task.id] = remaining.getValue(task.id) - length
                used[day] = used.getOrDefault(day, 0) + length
                cursor = sessionEnd.plusMinutes(BREAK_MINUTES)
                restedAt = cursor
            }
        }
        val unscheduled = order.filter { remaining.getValue(it.id) > 0 }.map { task ->
            UnscheduledTask(task.id, task.title, reason(task, remaining.getValue(task.id), need.getValue(task.id), now))
        }
        return Result(sessions, unscheduled)
    }

    /**
     * Minutes of a task's next session, given what it still needs ([left]) and the time here ([room]); 0 when none
     * should go here. Like the backend: 105 minutes become 75 + 30, never 90 + 15.
     */
    private fun sessionLength(left: Long, room: Long): Long {
        var length = minOf(MAX_SESSION_MINUTES, left, room)
        if (length <= 0 || length == left) return maxOf(length, 0)
        if (left - length < MIN_SESSION_MINUTES) length = left - MIN_SESSION_MINUTES
        return if (length >= MIN_SESSION_MINUTES) length else 0
    }

    private data class Stretch(val day: LocalDate, val start: LocalDateTime, val end: LocalDateTime)

    /** The free stretches of the request in time order. Today starts at the next quarter hour. */
    private fun freeTime(request: StudyPlanRequest, availability: List<AvailabilitySlot>, now: LocalDateTime): List<Stretch> {
        val earliest = now.withSecond(0).withNano(0).let { it.plusMinutes((15 - it.minute % 15).toLong() % 15) }
        val result = mutableListOf<Stretch>()
        var day = request.startDate
        while (!day.isAfter(request.endDate)) {
            val slots = if (availability.isEmpty()) {
                listOf(day.atTime(DEFAULT_STUDY_DAY_START) to day.atTime(DEFAULT_STUDY_DAY_END))
            } else {
                availability.filter { it.day == day.dayOfWeek }.sortedBy { it.start }.map { day.atTime(it.start) to day.atTime(it.end) }
            }
            for ((start, end) in slots) {
                val from = maxOf(start, earliest)
                if (from < end) result += Stretch(day, from, end)
            }
            day = day.plusDays(1)
        }
        return result
    }

    private val dayFormatter = DateTimeFormatter.ofPattern("EEE, MMM d", Locale.ENGLISH)

    private fun rationale(task: Task): String {
        val priority = task.priority.name.lowercase(Locale.ENGLISH)
        return task.dueAt?.let { "Due ${it.format(dayFormatter)}; $priority priority." } ?: "No deadline; $priority priority."
    }

    private fun reason(task: Task, remaining: Long, need: Long, now: LocalDateTime): String = when {
        task.dueAt != null && task.dueAt <= now -> "Its deadline has already passed."
        remaining == need && task.dueAt != null -> "There's no free time left before its deadline."
        remaining == need -> "There's no free time left in this period."
        task.dueAt != null -> "Needs about ${formatMinutes(remaining)} more than the free time before its deadline."
        else -> "Needs about ${formatMinutes(remaining)} more than the free time in this period."
    }

    private fun formatMinutes(minutes: Long): String {
        val hours = minutes / 60
        val rest = minutes % 60
        return when {
            hours == 0L -> "$rest min"
            rest == 0L -> "$hours h"
            else -> "$hours h $rest min"
        }
    }
}
