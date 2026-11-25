package com.smartstudent.ai.data.remote.dto

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

// Contract v0.5 proposal: the student's weekly free times, in their local time (the request's X-Timezone).

@Serializable
enum class WeekdayDto {
    @SerialName("monday") MONDAY,
    @SerialName("tuesday") TUESDAY,
    @SerialName("wednesday") WEDNESDAY,
    @SerialName("thursday") THURSDAY,
    @SerialName("friday") FRIDAY,
    @SerialName("saturday") SATURDAY,
    @SerialName("sunday") SUNDAY,
}

/** One weekly free time. Times are local wall-clock "HH:MM", with [endTime] after [startTime] on the same day. */
@Serializable
data class AvailabilitySlotDto(
    val day: WeekdayDto,
    @SerialName("start_time") val startTime: String,
    @SerialName("end_time") val endTime: String,
)

/** Body and response of `GET`/`PUT availability`. `PUT` replaces every slot. */
@Serializable
data class AvailabilityDto(val slots: List<AvailabilitySlotDto> = emptyList())
