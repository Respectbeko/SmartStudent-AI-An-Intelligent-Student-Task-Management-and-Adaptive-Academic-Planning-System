package com.smartstudent.ai.domain.model

import java.time.DayOfWeek
import java.time.Duration
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.LocalTime

enum class StudyPlanStatus {
    /** Made by the planner and waiting for the student. Nothing is saved until it's confirmed. */
    PROPOSED,

    /** The student's plan in effect. Confirming a new plan replaces it. */
    CONFIRMED,
}

/** A block of study time in local time. [taskId] is null when the session isn't tied to one task. */
data class StudySession(
    val id: String,
    val taskId: String?,
    val title: String,
    val start: LocalDateTime,
    val end: LocalDateTime,
    val rationale: String? = null,
) {
    val minutes: Long get() = Duration.between(start, end).toMinutes()
}

/** An open task the planner couldn't fit into the plan's period. */
data class UnscheduledTask(val taskId: String, val title: String, val reason: String? = null)

/**
 * A study plan. [startDate] and [endDate] are the period the student asked for (contract v0.5 proposal);
 * they're null when the backend doesn't send them, and [period] then comes from the sessions.
 */
data class StudyPlan(
    val id: String,
    val status: StudyPlanStatus,
    val sessions: List<StudySession>,
    val unscheduled: List<UnscheduledTask> = emptyList(),
    val summary: String? = null,
    val startDate: LocalDate? = null,
    val endDate: LocalDate? = null,
) {
    /** The days the plan covers, or null for a plan with neither a period nor sessions. */
    val period: ClosedRange<LocalDate>?
        get() {
            val first = startDate ?: sessions.minOfOrNull { it.start.toLocalDate() } ?: return null
            val last = endDate ?: sessions.maxOfOrNull { it.end.toLocalDate() } ?: first
            return first..maxOf(first, last)
        }
}

/** What the student asks the planner for. [taskIds] null means all open tasks. */
data class StudyPlanRequest(
    val startDate: LocalDate,
    val endDate: LocalDate,
    val dailyStudyMinutes: Int? = null,
    val taskIds: List<String>? = null,
)

/** Limits on a [StudyPlanRequest] (contract v0.5 proposal; the backend answers `422` outside them). */
object StudyPlanLimits {
    /** The longest period one plan covers, counting both the first and the last day. */
    const val MAX_DAYS = 14
    const val MIN_DAILY_MINUTES = 30
    const val MAX_DAILY_MINUTES = 720
    const val MAX_TASKS = 100
}

/** Limits on weekly free times (contract v0.5 proposal). */
object AvailabilityLimits {
    const val MIN_SLOT_MINUTES = 15
    const val MAX_SLOTS_PER_DAY = 6
}

/** Where a plan generation (a backend job) stands. */
sealed interface PlanGeneration {
    data object Running : PlanGeneration
    data class Succeeded(val planId: String) : PlanGeneration

    /** [message] is the backend's student-readable reason, if it sent one. */
    data class Failed(val message: String?) : PlanGeneration
}

/** A weekly free time in the student's local time, e.g. Monday 09:00–12:00. */
data class AvailabilitySlot(val day: DayOfWeek, val start: LocalTime, val end: LocalTime) {
    val minutes: Long get() = Duration.between(start, end).toMinutes()
}

/** Sorts slots by weekday (Monday first), then start time. */
val AvailabilityOrder: Comparator<AvailabilitySlot> = compareBy<AvailabilitySlot> { it.day }.thenBy { it.start }

/** The free time the planner assumes on every day when the student hasn't set any (contract v0.5 proposal). */
val DEFAULT_STUDY_DAY_START: LocalTime = LocalTime.of(9, 0)
val DEFAULT_STUDY_DAY_END: LocalTime = LocalTime.of(21, 0)
