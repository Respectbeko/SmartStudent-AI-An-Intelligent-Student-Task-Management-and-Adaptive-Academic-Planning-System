package com.smartstudent.ai.ui.navigation

import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.navigation.NavBackStackEntry
import androidx.navigation.NavDestination.Companion.hasRoute
import androidx.navigation.NavGraph.Companion.findStartDestination
import androidx.navigation.NavHostController
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import com.smartstudent.ai.ui.chat.ChatRoute
import com.smartstudent.ai.ui.dashboard.DashboardRoute
import com.smartstudent.ai.ui.documents.DocumentListRoute
import com.smartstudent.ai.ui.documents.ask.AskDocumentsRoute
import com.smartstudent.ai.ui.plan.StudyPlanRoute
import com.smartstudent.ai.ui.plan.availability.AvailabilityRoute
import com.smartstudent.ai.ui.plan.create.StudyPlanCreateRoute
import com.smartstudent.ai.ui.tasks.TaskListRoute
import com.smartstudent.ai.ui.tasks.detail.TaskDetailRoute
import com.smartstudent.ai.ui.tasks.edit.TaskEditRoute

@Composable
fun SmartStudentNavHost(navController: NavHostController, modifier: Modifier = Modifier) {
    NavHost(navController = navController, startDestination = Route.Dashboard, modifier = modifier) {
        composable<Route.Dashboard> { entry ->
            DashboardRoute(
                onTaskClick = { navController.navigateFrom(entry, Route.TaskDetail(it)) },
                onOpenAssistant = { navController.navigateToTopLevel(TopLevelDestination.CHAT) },
                onOpenStudyPlan = { navController.navigateToTopLevel(TopLevelDestination.PLAN) },
            )
        }
        composable<Route.Tasks> { entry ->
            TaskListRoute(
                onTaskClick = { navController.navigateFrom(entry, Route.TaskDetail(it)) },
                onAddTask = { navController.navigateFrom(entry, Route.TaskEdit()) },
            )
        }
        composable<Route.Chat> {
            ChatRoute()
        }
        composable<Route.StudyPlan> { entry ->
            // The create screen leaves the planner's job id here when it closes (see StudyPlanCreate below).
            val startedJobId by entry.savedStateHandle.getStateFlow<String?>(STARTED_PLAN_JOB, null).collectAsStateWithLifecycle()
            StudyPlanRoute(
                startedJobId = startedJobId,
                onStartedJobHandled = { entry.savedStateHandle[STARTED_PLAN_JOB] = null },
                onCreatePlan = { navController.navigateFrom(entry, Route.StudyPlanCreate) },
                onEditAvailability = { navController.navigateFrom(entry, Route.Availability) },
                onOpenTask = { navController.navigateFrom(entry, Route.TaskDetail(it)) },
            )
        }
        composable<Route.StudyPlanCreate> { entry ->
            StudyPlanCreateRoute(
                onStarted = { jobId ->
                    if (navController.currentBackStackEntry?.id == entry.id) {
                        navController.previousBackStackEntry
                            ?.takeIf { it.destination.hasRoute<Route.StudyPlan>() }
                            ?.savedStateHandle
                            ?.set(STARTED_PLAN_JOB, jobId)
                        navController.popBackStack()
                    }
                },
                onClose = { navController.popIfCurrent(entry) },
                onEditAvailability = { navController.navigateFrom(entry, Route.Availability) },
            )
        }
        composable<Route.Availability> { entry ->
            AvailabilityRoute(onDone = { navController.popIfCurrent(entry) })
        }
        composable<Route.Documents> { entry ->
            DocumentListRoute(onAsk = { navController.navigateFrom(entry, Route.AskDocuments) })
        }
        composable<Route.AskDocuments> { entry ->
            AskDocumentsRoute(onBack = { navController.popIfCurrent(entry) })
        }
        composable<Route.TaskDetail> { entry ->
            TaskDetailRoute(
                onBack = { navController.popIfCurrent(entry) },
                onEdit = { navController.navigateFrom(entry, Route.TaskEdit(it)) },
            )
        }
        composable<Route.TaskEdit> { entry ->
            TaskEditRoute(onDone = { navController.popIfCurrent(entry) })
        }
    }
}

/** Key in the study-plan entry's SavedStateHandle for the job the create screen started. */
private const val STARTED_PLAN_JOB = "studyPlan.startedJob"

/**
 * Bottom-bar navigation: keep one copy of each tab on the back stack and restore its
 * state (scroll position, filters) when the user returns to it.
 */
fun NavHostController.navigateToTopLevel(destination: TopLevelDestination) {
    navigate(destination.route) {
        popUpTo(graph.findStartDestination().id) { saveState = true }
        launchSingleTop = true
        restoreState = true
    }
}

/**
 * Navigates to [route] only while [entry] is still the current screen. A fast double tap would
 * otherwise open the same screen twice, and Back would then seem to do nothing.
 */
internal fun NavHostController.navigateFrom(entry: NavBackStackEntry, route: Route) {
    if (currentBackStackEntry?.id == entry.id) navigate(route)
}

/**
 * Pops [entry] only while it's still the current screen. A double tap on Back/Close, or a close
 * racing a finished save, would otherwise pop the screen underneath as well.
 */
internal fun NavHostController.popIfCurrent(entry: NavBackStackEntry) {
    if (currentBackStackEntry?.id == entry.id) popBackStack()
}
