package com.smartstudent.ai.ui.navigation

import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.navigation.NavGraph.Companion.findStartDestination
import androidx.navigation.NavHostController
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import com.smartstudent.ai.ui.chat.ChatRoute
import com.smartstudent.ai.ui.dashboard.DashboardRoute
import com.smartstudent.ai.ui.tasks.TaskListRoute
import com.smartstudent.ai.ui.tasks.detail.TaskDetailRoute

@Composable
fun SmartStudentNavHost(navController: NavHostController, modifier: Modifier = Modifier) {
    NavHost(navController = navController, startDestination = Route.Dashboard, modifier = modifier) {
        composable<Route.Dashboard> {
            DashboardRoute(
                onTaskClick = { navController.navigate(Route.TaskDetail(it)) },
                onOpenAssistant = { navController.navigateToTopLevel(TopLevelDestination.CHAT) },
            )
        }
        composable<Route.Tasks> {
            TaskListRoute(onTaskClick = { navController.navigate(Route.TaskDetail(it)) })
        }
        composable<Route.Chat> {
            ChatRoute()
        }
        composable<Route.TaskDetail> {
            TaskDetailRoute(onBack = { navController.popBackStack() })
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
