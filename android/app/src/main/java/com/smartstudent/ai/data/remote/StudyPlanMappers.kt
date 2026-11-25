package com.smartstudent.ai.data.remote

import com.smartstudent.ai.data.AppException
import com.smartstudent.ai.data.remote.dto.AvailabilityDto
import com.smartstudent.ai.data.remote.dto.AvailabilitySlotDto
import com.smartstudent.ai.data.remote.dto.JobDto
import com.smartstudent.ai.data.remote.dto.JobStatusDto
import com.smartstudent.ai.data.remote.dto.JobTypes
import com.smartstudent.ai.data.remote.dto.StudyPlanDto
import com.smartstudent.ai.data.remote.dto.StudyPlanGenerateRequest
import com.smartstudent.ai.data.remote.dto.StudyPlanStatusDto
import com.smartstudent.ai.data.remote.dto.StudySessionDto
import com.smartstudent.ai.data.remote.dto.UnscheduledTaskDto
import com.smartstudent.ai.data.remote.dto.WeekdayDto
import com.smartstudent.ai.domain.model.AvailabilityOrder
import com.smartstudent.ai.domain.model.AvailabilitySlot
import com.smartstudent.ai.domain.model.PlanGeneration
import com.smartstudent.ai.domain.model.StudyPlan
import com.smartstudent.ai.domain.model.StudyPlanRequest
import com.smartstudent.ai.domain.model.StudyPlanStatus
import com.smartstudent.ai.domain.model.StudySession
import com.smartstudent.ai.domain.model.UnscheduledTask
import java.time.DayOfWeek
import java.time.LocalDate
import java.time.LocalTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter

// Map inside `apiCall`: a value that breaks the contract (a bad date, a session that ends before it starts)
// throws, and `apiCall` turns it into AppException.Server.

fun StudyPlanRequest.toDto(): StudyPlanGenerateRequest = StudyPlanGenerateRequest(
    startDate = startDate.toString(),
    endDate = endDate.toString(),
    dailyStudyMinutes = dailyStudyMinutes,
    taskIds = taskIds,
)

fun StudyPlanDto.toDomain(zone: ZoneId): StudyPlan = StudyPlan(
    id = id,
    status = when (status) {
        StudyPlanStatusDto.PROPOSED -> StudyPlanStatus.PROPOSED
        StudyPlanStatusDto.CONFIRMED -> StudyPlanStatus.CONFIRMED
    },
    sessions = sessions.map { it.toDomain(zone) }.sortedBy { it.start },
    unscheduled = unscheduled.map(UnscheduledTaskDto::toDomain),
    summary = summary?.takeIf { it.isNotBlank() },
    startDate = startDate?.let(LocalDate::parse),
    endDate = endDate?.let(LocalDate::parse),
)

fun StudySessionDto.toDomain(zone: ZoneId): StudySession {
    val start = parseInstantToLocal(startAt, zone)
    val end = parseInstantToLocal(endAt, zone)
    if (!end.isAfter(start)) throw AppException.Server()
    return StudySession(
        id = id,
        taskId = taskId?.takeIf { it.isNotBlank() },
        title = title,
        start = start,
        end = end,
        rationale = rationale?.takeIf { it.isNotBlank() },
    )
}

fun UnscheduledTaskDto.toDomain(): UnscheduledTask = UnscheduledTask(taskId, title, reason?.takeIf { it.isNotBlank() })

/** A study-plan job's state. A job of another type, or a success without a plan id, breaks the contract. */
fun JobDto.toPlanGeneration(): PlanGeneration {
    if (type != JobTypes.STUDY_PLAN_GENERATION) throw AppException.Server()
    return when (status) {
        JobStatusDto.QUEUED, JobStatusDto.RUNNING -> PlanGeneration.Running
        JobStatusDto.SUCCEEDED -> PlanGeneration.Succeeded(resultId?.takeIf { it.isNotBlank() } ?: throw AppException.Server())
        JobStatusDto.FAILED -> PlanGeneration.Failed(errorMessage?.takeIf { it.isNotBlank() })
    }
}

private val wireTime: DateTimeFormatter = DateTimeFormatter.ofPattern("HH:mm")

fun AvailabilityDto.toDomain(): List<AvailabilitySlot> = slots.map { it.toDomain() }.sortedWith(AvailabilityOrder)

fun AvailabilitySlotDto.toDomain(): AvailabilitySlot {
    val start = LocalTime.parse(startTime)
    val end = LocalTime.parse(endTime)
    if (!end.isAfter(start)) throw AppException.Server()
    return AvailabilitySlot(day.toDayOfWeek(), start, end)
}

fun List<AvailabilitySlot>.toAvailabilityDto(): AvailabilityDto = AvailabilityDto(
    sortedWith(AvailabilityOrder).map { AvailabilitySlotDto(it.day.toWeekdayDto(), it.start.format(wireTime), it.end.format(wireTime)) },
)

// WeekdayDto lists the days Monday first, like DayOfWeek, so the ordinals match.
private fun WeekdayDto.toDayOfWeek(): DayOfWeek = DayOfWeek.entries[ordinal]
private fun DayOfWeek.toWeekdayDto(): WeekdayDto = WeekdayDto.entries[ordinal]
