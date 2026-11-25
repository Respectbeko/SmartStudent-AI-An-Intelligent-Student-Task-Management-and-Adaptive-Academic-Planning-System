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
 * backend. It isn't the AI planner: it fills the free times in order, earliest deadline first, and reports what
 * didn't fit. The real plan comes from the backend's planning agents.
 */
internal object SamplePlanner {
    /** Rough study time per task, by priority. */
    fun neededMinutes(priority: TaskPriority): Long = when (priority) {
        TaskPriority.HIGH -> 180
        TaskPriority.MEDIUM -> 120
        TaskPriority.LOW -> 60
    }

    const val MAX_SESSION_MINUTES = 90L

    /** Leftover pieces shorter than this aren't used, unless they finish the task. */
    const val MIN_SESSION_MINUTES = 30L

    /** A break after every session, so two sessions never run back to back. */
    const val BREAK_MINUTES = 15L

    data class Result(val sessions: List<StudySession>, val unscheduled: List<UnscheduledTask>)

    fun plan(
        tasks: List<Task>,
        request: StudyPlanRequest,
        availability: List<AvailabilitySlot>,
        now: LocalDateTime,
        newSessionId: () -> String,
    ): Result {
        val wanted = request.taskIds?.toSet()
        val candidates = tasks
            .filter { it.status != TaskStatus.DONE && (wanted == null || it.id in wanted) }
            .sortedWith(compareBy<Task, LocalDateTime?>(nullsLast()) { it.dueAt }.thenByDescending { it.priority })

        val free = freeTime(request, availability, now)
        val used = mutableMapOf<LocalDate, Long>()
        val dailyCap = request.dailyStudyMinutes?.toLong()
        val windowEnd = request.endDate.plusDays(1).atStartOfDay()

        val sessions = mutableListOf<StudySession>()
        val unscheduled = mutableListOf<UnscheduledTask>()
        for (task in candidates) {
            val need = neededMinutes(task.priority)
            val limit = task.dueAt?.let { minOf(it, windowEnd) } ?: windowEnd
            var remaining = need
            for ((date, intervals) in free) {
                if (remaining == 0L) break
                var index = 0
                while (remaining > 0 && index < intervals.size) {
                    val (start, end) = intervals[index]
                    val usable = Duration.between(start, minOf(end, limit)).toMinutes()
                    val capLeft = dailyCap?.let { it - used.getOrDefault(date, 0) } ?: Long.MAX_VALUE
                    val length = minOf(remaining, MAX_SESSION_MINUTES, usable, capLeft)
                    if (length <= 0 || (length < MIN_SESSION_MINUTES && length < remaining)) {
                        index++
                        continue
                    }
                    val sessionEnd = start.plusMinutes(length)
                    sessions += StudySession(
                        id = newSessionId(),
                        taskId = task.id,
                        title = task.title,
                        start = start,
                        end = sessionEnd,
                        rationale = rationale(task),
                    )
                    intervals[index] = sessionEnd.plusMinutes(BREAK_MINUTES) to end
                    used[date] = used.getOrDefault(date, 0) + length
                    remaining -= length
                }
            }
            if (remaining > 0) unscheduled += UnscheduledTask(task.id, task.title, reason(task, remaining, need, now))
        }
        return Result(sessions.sortedBy { it.start }, unscheduled)
    }

    /** Free intervals per day of the request, in date order. Today starts at the next quarter hour. */
    private fun freeTime(
        request: StudyPlanRequest,
        availability: List<AvailabilitySlot>,
        now: LocalDateTime,
    ): Map<LocalDate, MutableList<Pair<LocalDateTime, LocalDateTime>>> {
        val earliest = now.withSecond(0).withNano(0).let { it.plusMinutes((15 - it.minute % 15).toLong() % 15) }
        val result = linkedMapOf<LocalDate, MutableList<Pair<LocalDateTime, LocalDateTime>>>()
        var date = request.startDate
        while (!date.isAfter(request.endDate)) {
            val day = date
            val slots = if (availability.isEmpty()) {
                listOf(day.atTime(DEFAULT_STUDY_DAY_START) to day.atTime(DEFAULT_STUDY_DAY_END))
            } else {
                availability.filter { it.day == day.dayOfWeek }.sortedBy { it.start }.map { day.atTime(it.start) to day.atTime(it.end) }
            }
            result[day] = slots
                .map { (start, end) -> maxOf(start, earliest) to end }
                .filter { (start, end) -> start < end }
                .toMutableList()
            date = date.plusDays(1)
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
