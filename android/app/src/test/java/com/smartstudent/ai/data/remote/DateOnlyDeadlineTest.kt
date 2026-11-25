package com.smartstudent.ai.data.remote

import com.smartstudent.ai.data.remote.dto.TaskDto
import com.smartstudent.ai.domain.model.toDraft
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.LocalDateTime
import java.time.ZoneId

/**
 * A date-only deadline keeps its day when the phone is in another time zone than where it was set
 * (see [parseDueAt]). The task here is "due 20 Nov", set in Istanbul (UTC+3): 23:59 there is 20:59 UTC.
 */
class DateOnlyDeadlineTest {

    private val dueNov20SetInIstanbul = "2026-11-20T20:59:00Z"
    private val nov20EndOfDay = LocalDateTime.of(2026, 11, 20, 23, 59)

    private fun task(dueAt: String, dateOnly: Boolean) = TaskDto(
        id = "1",
        title = "Essay",
        dueAt = dueAt,
        dueDateOnly = dateOnly,
        createdAt = "2026-11-01T10:00:00Z",
        updatedAt = "2026-11-01T10:00:00Z",
    )

    @Test
    fun `with due_date the day is kept in every zone, also beyond 12 hours`() {
        val zones = listOf("Europe/Istanbul", "Asia/Tokyo", "Pacific/Honolulu", "Pacific/Kiritimati", "Pacific/Pago_Pago")

        for (zone in zones) {
            val task = task(dueNov20SetInIstanbul, dateOnly = true).copy(dueDate = "2026-11-20").toDomain(ZoneId.of(zone))
            assertEquals(zone, nov20EndOfDay, task.dueAt)
        }
    }

    @Test
    fun `due_date is ignored when the deadline isn't date-only`() {
        val task = task("2026-11-20T14:00:00Z", dateOnly = false).copy(dueDate = "2026-11-25").toDomain(ZoneId.of("Europe/Istanbul"))

        assertEquals(LocalDateTime.of(2026, 11, 20, 17, 0), task.dueAt)
    }

    @Test
    fun `date-only deadline keeps its day in every zone within 12 hours of where it was set`() {
        // Tokyo +9 (was 21 Nov 05:59), London +0 (was overdue from 20:59), New York -5, Los Angeles -8,
        // Auckland +13 in November.
        val zones = listOf("Europe/Istanbul", "Asia/Tokyo", "Europe/London", "America/New_York", "America/Los_Angeles", "Pacific/Auckland")

        for (zone in zones) {
            val task = task(dueNov20SetInIstanbul, dateOnly = true).toDomain(ZoneId.of(zone))
            assertEquals(zone, nov20EndOfDay, task.dueAt)
            assertTrue(zone, task.dueDateOnly)
        }
    }

    @Test
    fun `saving a date-only task elsewhere keeps the day`() {
        val tokyo = ZoneId.of("Asia/Tokyo")

        val saved = task(dueNov20SetInIstanbul, dateOnly = true).toDomain(tokyo).toDraft().toPatchBody(tokyo)

        // Still 20 Nov, now anchored at 23:59 Tokyo time. Before the fix this sent 21 Nov.
        assertEquals("\"2026-11-20T23:59:00+09:00\"", saved["due_at"].toString())
    }

    @Test
    fun `a deadline with a time still converts to local time`() {
        val task = task("2026-11-20T20:59:00Z", dateOnly = false).toDomain(ZoneId.of("Asia/Tokyo"))

        assertEquals(LocalDateTime.of(2026, 11, 21, 5, 59), task.dueAt)
    }

    @Test
    fun `the nearest 23_59 is chosen within a 24 hour window`() {
        val nov20 = LocalDateTime.of(2026, 11, 20, 0, 0)

        assertEquals(nov20EndOfDay, dateOnlyDeadlineNear(nov20.withHour(23).withMinute(59)))
        assertEquals(nov20EndOfDay, dateOnlyDeadlineNear(nov20.withHour(11).withMinute(59)))
        assertEquals(nov20EndOfDay, dateOnlyDeadlineNear(nov20.plusDays(1).withHour(11).withMinute(58)))
        assertEquals(nov20EndOfDay.minusDays(1), dateOnlyDeadlineNear(nov20.withHour(11).withMinute(58)))
        assertEquals(nov20EndOfDay.plusDays(1), dateOnlyDeadlineNear(nov20.plusDays(1).withHour(11).withMinute(59)))
    }
}
