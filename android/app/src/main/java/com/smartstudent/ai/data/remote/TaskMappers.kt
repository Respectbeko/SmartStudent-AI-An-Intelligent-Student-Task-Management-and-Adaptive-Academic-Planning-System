package com.smartstudent.ai.data.remote

import com.smartstudent.ai.data.remote.dto.ConfirmedProposalDto
import com.smartstudent.ai.data.remote.dto.TaskCreateRequest
import com.smartstudent.ai.data.remote.dto.TaskDto
import com.smartstudent.ai.data.remote.dto.TaskPriorityDto
import com.smartstudent.ai.data.remote.dto.TaskStatusDto
import com.smartstudent.ai.data.remote.dto.TaskUpdateRequest
import com.smartstudent.ai.domain.model.ConfirmedProposal
import com.smartstudent.ai.domain.model.DATE_ONLY_DUE_TIME
import com.smartstudent.ai.domain.model.Task
import com.smartstudent.ai.domain.model.TaskDraft
import com.smartstudent.ai.domain.model.TaskPriority
import com.smartstudent.ai.domain.model.TaskStatus
import com.smartstudent.ai.domain.model.toDraft
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.encodeToJsonElement
import kotlinx.serialization.json.jsonObject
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
 * Reads a wire `due_at` into local time. Every DTO with a deadline (tasks, and later proposed tasks)
 * must go through here rather than [parseInstantToLocal].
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

fun TaskDto.toDomain(zone: ZoneId = ZoneId.systemDefault()): Task = Task(
    id = id,
    title = title,
    course = course.orEmpty(),
    description = description.orEmpty(),
    dueAt = dueAt?.let { parseDueAt(it, dueDateOnly, zone) },
    priority = priority.toDomain(),
    status = status.toDomain(),
    dueDateOnly = dueAt != null && dueDateOnly,
)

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
    priority = priority.toDto(),
)

/** The create fields plus the proposal id. `ContractJsonTest` checks the two field lists stay the same. */
fun ConfirmedProposal.toDto(zone: ZoneId = ZoneId.systemDefault()): ConfirmedProposalDto = draft.toCreateRequest(zone).let {
    ConfirmedProposalDto(
        proposalId = proposalId,
        title = it.title,
        description = it.description,
        course = it.course,
        dueAt = it.dueAt,
        dueDateOnly = it.dueDateOnly,
        priority = it.priority,
    )
}

/** The nullable task fields a PATCH can clear by sending an explicit `null` (contract v0.3 proposal). */
enum class ClearableTaskField(val wireName: String) {
    DESCRIPTION("description"),
    COURSE("course"),
    DUE_AT("due_at"),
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
 * The PATCH body that sets every editable field to this draft's value. A blank description or course
 * and a missing deadline are sent as `null`, so the backend clears them.
 */
fun TaskDraft.toPatchBody(zone: ZoneId = ZoneId.systemDefault(), json: Json = NetworkModule.json): JsonObject {
    // A full update carries exactly the create fields, so it's built from the create body rather than a copy of it.
    val values = toCreateRequest(zone)
    return json.encodeToJsonElement(values).jsonObject.withNulls(
        buildSet {
            if (values.description == null) add(ClearableTaskField.DESCRIPTION)
            if (values.course == null) add(ClearableTaskField.COURSE)
            if (values.dueAt == null) add(ClearableTaskField.DUE_AT)
        },
    )
}
