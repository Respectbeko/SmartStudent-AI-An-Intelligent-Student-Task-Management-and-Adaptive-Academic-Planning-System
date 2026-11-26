package com.smartstudent.ai.data.remote

import com.smartstudent.ai.data.remote.dto.ConfirmedProposalDto
import com.smartstudent.ai.data.remote.dto.TaskCategoryDto
import com.smartstudent.ai.data.remote.dto.TaskCreateRequest
import com.smartstudent.ai.data.remote.dto.TaskDto
import com.smartstudent.ai.data.remote.dto.TaskPriorityDto
import com.smartstudent.ai.data.remote.dto.TaskStatusDto
import com.smartstudent.ai.data.remote.dto.TaskUpdateRequest
import com.smartstudent.ai.domain.model.ConfirmedProposal
import com.smartstudent.ai.domain.model.DATE_ONLY_DUE_TIME
import com.smartstudent.ai.domain.model.Task
import com.smartstudent.ai.domain.model.TaskCategory
import com.smartstudent.ai.domain.model.TaskDraft
import com.smartstudent.ai.domain.model.TaskPriority
import com.smartstudent.ai.domain.model.TaskStatus
import com.smartstudent.ai.domain.model.toDraft
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.encodeToJsonElement
import kotlinx.serialization.json.jsonObject
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter

// The backend speaks UTC instants; the app shows local wall-clock time.

fun parseInstantToLocal(isoDateTime: String, zone: ZoneId): LocalDateTime =
    OffsetDateTime.parse(isoDateTime).atZoneSameInstant(zone).toLocalDateTime()

fun formatLocalAsInstant(local: LocalDateTime, zone: ZoneId): String =
    local.atZone(zone).toOffsetDateTime().format(DateTimeFormatter.ISO_OFFSET_DATE_TIME)

/**
 * Reads a wire deadline into local time. Every DTO with a deadline (tasks and proposed tasks) must go
 * through here rather than [parseInstantToLocal]. Null when there is no deadline.
 *
 * Since v0.4 a date-only deadline also carries `due_date`, which is used as is (23:59 that day here), so
 * the day can't shift. Without it (an older backend), the day comes from `due_at` through [parseDueAt].
 * A `due_date` that isn't "YYYY-MM-DD" throws `DateTimeParseException`, which `apiCall` maps to `Server`.
 */
fun parseDeadline(dueAt: String?, dueDate: String?, dateOnly: Boolean, zone: ZoneId): LocalDateTime? = when {
    dateOnly && dueDate != null -> LocalDate.parse(dueDate).atTime(DATE_ONLY_DUE_TIME)
    dueAt != null -> parseDueAt(dueAt, dateOnly, zone)
    else -> null
}

/**
 * Reads a wire `due_at` into local time (the fallback of [parseDeadline] when there's no `due_date`).
 *
 * A date-only deadline is 23:59 in the zone where it was set (contract v0.3). Converted to another zone,
 * that instant lands on another time, and from about UTC+3 → UTC+9 on the next day: "due 20 Nov" set in
 * Istanbul would show as 21 Nov 05:59 in Tokyo, and saving the task would store the wrong day. So a
 * date-only deadline is read as the day whose 23:59 is nearest to the instant, then shown as 23:59 here.
 * That's right for zone differences up to ±12 h. It assumes the backend stores 23:59 as the contract
 * says: a start-of-day 00:00 would read as the day before.
 */
fun parseDueAt(isoDateTime: String, dateOnly: Boolean, zone: ZoneId): LocalDateTime {
    val local = parseInstantToLocal(isoDateTime, zone)
    return if (dateOnly) dateOnlyDeadlineNear(local) else local
}

/** The 23:59 deadline nearest to [local]: every time from 11:59 to 11:58 the next day maps to that day's 23:59. */
internal fun dateOnlyDeadlineNear(local: LocalDateTime): LocalDateTime =
    local.plusMinutes(1).minusHours(12).toLocalDate().atTime(DATE_ONLY_DUE_TIME)

fun TaskDto.toDomain(zone: ZoneId = ZoneId.systemDefault()): Task {
    val deadline = parseDeadline(dueAt, dueDate, dueDateOnly, zone)
    return Task(
        id = id,
        title = title,
        course = course.orEmpty(),
        description = description.orEmpty(),
        dueAt = deadline,
        priority = priority.toDomain(),
        status = status.toDomain(),
        dueDateOnly = deadline != null && dueDateOnly,
        category = category?.toDomain(),
        estimatedMinutes = estimatedMinutes,
    )
}

fun TaskCategoryDto.toDomain(): TaskCategory = when (this) {
    TaskCategoryDto.ASSIGNMENT -> TaskCategory.ASSIGNMENT
    TaskCategoryDto.EXAM -> TaskCategory.EXAM
    TaskCategoryDto.PROJECT -> TaskCategory.PROJECT
    TaskCategoryDto.QUIZ -> TaskCategory.QUIZ
    TaskCategoryDto.PRESENTATION -> TaskCategory.PRESENTATION
    TaskCategoryDto.OTHER -> TaskCategory.OTHER
}

fun TaskCategory.toDto(): TaskCategoryDto = when (this) {
    TaskCategory.ASSIGNMENT -> TaskCategoryDto.ASSIGNMENT
    TaskCategory.EXAM -> TaskCategoryDto.EXAM
    TaskCategory.PROJECT -> TaskCategoryDto.PROJECT
    TaskCategory.QUIZ -> TaskCategoryDto.QUIZ
    TaskCategory.PRESENTATION -> TaskCategoryDto.PRESENTATION
    TaskCategory.OTHER -> TaskCategoryDto.OTHER
}

fun TaskPriorityDto.toDomain(): TaskPriority = when (this) {
    TaskPriorityDto.LOW -> TaskPriority.LOW
    TaskPriorityDto.MEDIUM -> TaskPriority.MEDIUM
    TaskPriorityDto.HIGH -> TaskPriority.HIGH
}

fun TaskPriority.toDto(): TaskPriorityDto = when (this) {
    TaskPriority.LOW -> TaskPriorityDto.LOW
    TaskPriority.MEDIUM -> TaskPriorityDto.MEDIUM
    TaskPriority.HIGH -> TaskPriorityDto.HIGH
}

fun TaskStatusDto.toDomain(): TaskStatus = when (this) {
    TaskStatusDto.TODO -> TaskStatus.TODO
    TaskStatusDto.IN_PROGRESS -> TaskStatus.IN_PROGRESS
    TaskStatusDto.DONE -> TaskStatus.DONE
}

fun TaskStatus.toDto(): TaskStatusDto = when (this) {
    TaskStatus.TODO -> TaskStatusDto.TODO
    TaskStatus.IN_PROGRESS -> TaskStatusDto.IN_PROGRESS
    TaskStatus.DONE -> TaskStatusDto.DONE
}

fun Task.toCreateRequest(zone: ZoneId = ZoneId.systemDefault()): TaskCreateRequest = toDraft().toCreateRequest(zone)

fun TaskDraft.toCreateRequest(zone: ZoneId = ZoneId.systemDefault()): TaskCreateRequest = TaskCreateRequest(
    title = title.trim(),
    description = description.trim().ifEmpty { null },
    course = course.trim().ifEmpty { null },
    dueAt = dueAt?.let { formatLocalAsInstant(it, zone) },
    dueDateOnly = dueDateOnly,
    // v0.4: the day itself, so the backend computes 23:59 in X-Timezone and the day never shifts.
    dueDate = if (dueDateOnly) dueDate?.toString() else null,
    priority = priority.toDto(),
    category = category?.toDto(),
    estimatedMinutes = estimatedMinutes,
)

/**
 * The create fields plus the proposal id, without `estimated_minutes`: the confirm endpoint doesn't take it
 * (contract v0.5), so an estimate can be added after the task is saved. `ContractJsonTest` checks the field lists.
 */
fun ConfirmedProposal.toDto(zone: ZoneId = ZoneId.systemDefault()): ConfirmedProposalDto = draft.toCreateRequest(zone).let {
    ConfirmedProposalDto(
        proposalId = proposalId,
        title = it.title,
        description = it.description,
        course = it.course,
        dueAt = it.dueAt,
        dueDateOnly = it.dueDateOnly,
        dueDate = it.dueDate,
        priority = it.priority,
        category = it.category,
    )
}

/** The nullable task fields a PATCH can clear by sending an explicit `null` (contract v0.3 proposal). */
enum class ClearableTaskField(val wireName: String) {
    DESCRIPTION("description"),
    COURSE("course"),
    DUE_AT("due_at"),

    /** v0.4: cleared whenever the deadline isn't date-only, so no stale day stays behind. */
    DUE_DATE("due_date"),

    /** v0.5: cleared when the student removes the estimate. */
    ESTIMATED_MINUTES("estimated_minutes"),
}

/**
 * A `PATCH tasks/{id}` body: the non-null fields of [request], plus an explicit `null` for each field in
 * [cleared]. The shared [Json] omits nulls (`explicitNulls = false`), so clearing has to go through here.
 */
fun patchBody(
    request: TaskUpdateRequest,
    cleared: Set<ClearableTaskField> = emptySet(),
    json: Json = NetworkModule.json,
): JsonObject = json.encodeToJsonElement(request).jsonObject.withNulls(cleared)

private fun JsonObject.withNulls(cleared: Set<ClearableTaskField>) = JsonObject(this + cleared.associate { it.wireName to JsonNull })

/**
 * The PATCH body that sets every editable field to this draft's value. A blank description or course,
 * a missing deadline and a missing estimate are sent as `null`, so the backend clears them.
 */
fun TaskDraft.toPatchBody(zone: ZoneId = ZoneId.systemDefault(), json: Json = NetworkModule.json): JsonObject {
    // A full update carries exactly the create fields, so it's built from the create body rather than a copy of it.
    val values = toCreateRequest(zone)
    return json.encodeToJsonElement(values).jsonObject.withNulls(
        buildSet {
            if (values.description == null) add(ClearableTaskField.DESCRIPTION)
            if (values.course == null) add(ClearableTaskField.COURSE)
            if (values.dueAt == null) add(ClearableTaskField.DUE_AT)
            if (values.dueDate == null) add(ClearableTaskField.DUE_DATE)
            if (values.estimatedMinutes == null) add(ClearableTaskField.ESTIMATED_MINUTES)
        },
    )
}
