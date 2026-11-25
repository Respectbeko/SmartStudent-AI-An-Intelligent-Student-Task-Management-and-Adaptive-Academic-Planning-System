package com.smartstudent.ai.ui.plan.create

import com.smartstudent.ai.domain.model.StudyPlanLimits
import java.time.LocalDate
import java.time.temporal.ChronoUnit

enum class PlanPeriodError { START_IN_PAST, END_BEFORE_START, TOO_LONG }

enum class PlanTasksError { NONE_SELECTED, TOO_MANY }

data class StudyPlanFormErrors(val period: PlanPeriodError? = null, val tasks: PlanTasksError? = null) {
    val hasErrors: Boolean get() = period != null || tasks != null
}

/** Checks the study-plan request like the backend does (contract v0.5 proposal), so most `422`s never happen. */
fun validatePlanForm(
    startDate: LocalDate,
    endDate: LocalDate,
    allTasks: Boolean,
    selectedTaskCount: Int,
    today: LocalDate,
): StudyPlanFormErrors = StudyPlanFormErrors(
    period = when {
        startDate < today -> PlanPeriodError.START_IN_PAST
        endDate < startDate -> PlanPeriodError.END_BEFORE_START
        ChronoUnit.DAYS.between(startDate, endDate) >= StudyPlanLimits.MAX_DAYS -> PlanPeriodError.TOO_LONG
        else -> null
    },
    tasks = when {
        allTasks -> null
        selectedTaskCount == 0 -> PlanTasksError.NONE_SELECTED
        selectedTaskCount > StudyPlanLimits.MAX_TASKS -> PlanTasksError.TOO_MANY
        else -> null
    },
)
