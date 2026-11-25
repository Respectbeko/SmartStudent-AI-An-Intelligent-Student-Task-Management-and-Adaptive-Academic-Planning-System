package com.smartstudent.ai.ui.plan

import com.smartstudent.ai.domain.model.AvailabilitySlot
import com.smartstudent.ai.domain.model.StudyPlanLimits
import com.smartstudent.ai.ui.plan.availability.SlotError
import com.smartstudent.ai.ui.plan.availability.slotError
import com.smartstudent.ai.ui.plan.create.PlanPeriodError
import com.smartstudent.ai.ui.plan.create.PlanTasksError
import com.smartstudent.ai.ui.plan.create.validatePlanForm
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Test
import java.time.DayOfWeek
import java.time.LocalDate
import java.time.LocalTime

class StudyPlanValidationTest {

    private val today = LocalDate.of(2026, 11, 25)

    private fun period(start: LocalDate, end: LocalDate) = validatePlanForm(start, end, allTasks = true, selectedTaskCount = 0, today).period

    @Test
    fun `the period must start today or later, end on or after its start, and cover at most 14 days`() {
        assertNull(period(today, today))
        assertNull(period(today, today.plusDays(StudyPlanLimits.MAX_DAYS - 1L)))
        assertEquals(PlanPeriodError.TOO_LONG, period(today, today.plusDays(StudyPlanLimits.MAX_DAYS.toLong())))
        assertEquals(PlanPeriodError.START_IN_PAST, period(today.minusDays(1), today))
        assertEquals(PlanPeriodError.END_BEFORE_START, period(today.plusDays(2), today.plusDays(1)))
    }

    @Test
    fun `chosen tasks must be at least one and at most the limit, unless all tasks are planned`() {
        fun tasks(all: Boolean, count: Int) = validatePlanForm(today, today, all, count, today).tasks

        assertNull(tasks(all = true, count = 0))
        assertNull(tasks(all = false, count = 1))
        assertEquals(PlanTasksError.NONE_SELECTED, tasks(all = false, count = 0))
        assertEquals(PlanTasksError.TOO_MANY, tasks(all = false, count = StudyPlanLimits.MAX_TASKS + 1))
        assertFalse(validatePlanForm(today, today, false, 1, today).hasErrors)
    }

    private fun slot(day: DayOfWeek, start: String, end: String) = AvailabilitySlot(day, LocalTime.parse(start), LocalTime.parse(end))

    @Test
    fun `a free time must end after it starts, last 15 minutes and not overlap another on the same day`() {
        val existing = listOf(slot(DayOfWeek.MONDAY, "09:00", "12:00"))

        assertNull(slotError(slot(DayOfWeek.MONDAY, "12:00", "13:00"), existing)) // touching is fine
        assertNull(slotError(slot(DayOfWeek.TUESDAY, "10:00", "11:00"), existing)) // another day
        assertEquals(SlotError.OVERLAPS, slotError(slot(DayOfWeek.MONDAY, "11:30", "13:00"), existing))
        assertEquals(SlotError.OVERLAPS, slotError(slot(DayOfWeek.MONDAY, "08:00", "13:00"), existing))
        assertEquals(SlotError.END_NOT_AFTER_START, slotError(slot(DayOfWeek.MONDAY, "14:00", "14:00"), existing))
        assertEquals(SlotError.END_NOT_AFTER_START, slotError(slot(DayOfWeek.MONDAY, "15:00", "14:00"), existing))
        assertEquals(SlotError.TOO_SHORT, slotError(slot(DayOfWeek.MONDAY, "14:00", "14:10"), existing))
    }

    @Test
    fun `at most six free times per day`() {
        val six = (0 until 6).map { slot(DayOfWeek.FRIDAY, "%02d:00".format(it * 2), "%02d:00".format(it * 2 + 1)) }

        assertEquals(SlotError.TOO_MANY, slotError(slot(DayOfWeek.FRIDAY, "20:00", "21:00"), six))
        assertNull(slotError(slot(DayOfWeek.SATURDAY, "20:00", "21:00"), six))
    }
}
