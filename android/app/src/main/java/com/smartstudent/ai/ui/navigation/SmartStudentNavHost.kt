package com.smartstudent.ai.ui.navigation

import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.navigation.NavBackStackEntry
import androidx.navigation.NavGraph.Companion.findStartDestination
import androidx.navigation.NavHostController
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import com.smartstudent.ai.ui.chat.ChatRoute
import com.smartstudent.ai.ui.dashboard.DashboardRoute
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
