package com.smartstudent.ai.ui.navigation

import androidx.annotation.DrawableRes
import androidx.annotation.StringRes
import com.smartstudent.ai.R
import kotlinx.serialization.Serializable

/**
 * Type-safe navigation destinations. Add new screens here,
 * then register them in [SmartStudentNavHost].
 */
@Serializable
sealed interface Route {
    @Serializable data object SignIn : Route
    @Serializable data object Register : Route
    @Serializable data object Dashboard : Route
    @Serializable data object Tasks : Route
    @Serializable data object Chat : Route
    @Serializable data object StudyPlan : Route
    @Serializable data object StudyPlanCreate : Route
    @Serializable data object Availability : Route
    @Serializable data object Documents : Route
    @Serializable data object AskDocuments : Route
    @Serializable data class TaskDetail(val taskId: String) : Route

    /** Create a task when [taskId] is null, otherwise edit it. */
    @Serializable data class TaskEdit(val taskId: String? = null) : Route
}

/** Destinations shown in the bottom navigation bar, in display order. */
enum class TopLevelDestination(
    val route: Route,
    @param:DrawableRes val icon: Int,
    @param:StringRes val label: Int,
) {
    DASHBOARD(Route.Dashboard, R.drawable.ic_home, R.string.nav_dashboard),
    TASKS(Route.Tasks, R.drawable.ic_tasks, R.string.nav_tasks),
    PLAN(Route.StudyPlan, R.drawable.ic_plan, R.string.nav_plan),
    CHAT(Route.Chat, R.drawable.ic_chat, R.string.nav_chat),
    DOCUMENTS(Route.Documents, R.drawable.ic_documents, R.string.nav_documents),
}
