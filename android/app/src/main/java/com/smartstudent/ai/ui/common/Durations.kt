package com.smartstudent.ai.ui.common

import androidx.compose.runtime.Composable
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import com.smartstudent.ai.R

/** A length of time for display: "45 min", "2 hours", "1 h 30 min". */
@Composable
fun durationLabel(minutes: Long): String {
    val hours = (minutes / 60).toInt()
    val rest = (minutes % 60).toInt()
    return when {
        hours == 0 -> pluralStringResource(R.plurals.plan_minutes, rest, rest)
        rest == 0 -> pluralStringResource(R.plurals.plan_hours, hours, hours)
        else -> stringResource(R.string.plan_hours_minutes, hours, rest)
    }
}
