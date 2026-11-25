package com.smartstudent.ai.ui.plan.availability

import com.smartstudent.ai.domain.model.AvailabilityLimits
import com.smartstudent.ai.domain.model.AvailabilitySlot

enum class SlotError { END_NOT_AFTER_START, TOO_SHORT, OVERLAPS, TOO_MANY }

/** Why [slot] can't be added to [existing], or null if it can. Slots on the same day may touch but not overlap. */
fun slotError(slot: AvailabilitySlot, existing: List<AvailabilitySlot>): SlotError? {
    val sameDay = existing.filter { it.day == slot.day }
    return when {
        !slot.end.isAfter(slot.start) -> SlotError.END_NOT_AFTER_START
        slot.minutes < AvailabilityLimits.MIN_SLOT_MINUTES -> SlotError.TOO_SHORT
        sameDay.size >= AvailabilityLimits.MAX_SLOTS_PER_DAY -> SlotError.TOO_MANY
        sameDay.any { it.start < slot.end && slot.start < it.end } -> SlotError.OVERLAPS
        else -> null
    }
}
