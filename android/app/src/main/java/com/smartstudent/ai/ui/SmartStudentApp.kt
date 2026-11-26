package com.smartstudent.ai.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextOverflow
import androidx.navigation.NavDestination
import androidx.navigation.NavDestination.Companion.hasRoute
import androidx.navigation.NavDestination.Companion.hierarchy
import androidx.navigation.compose.currentBackStackEntryAsState
import androidx.navigation.compose.rememberNavController
import com.smartstudent.ai.data.session.SessionState
import com.smartstudent.ai.ui.navigation.AuthNavHost
import com.smartstudent.ai.ui.navigation.SmartStudentNavHost
import com.smartstudent.ai.ui.navigation.TopLevelDestination
import com.smartstudent.ai.ui.navigation.navigateToTopLevel

/**
 * App shell. Signed out, it shows sign-in and registration; signed in, the main screens. Signing out
 * (or a rejected token) drops the main screens and their state, so the next student starts fresh.
 */
@Composable
fun SmartStudentApp(session: SessionState) {
    when (session) {
        // Reading the stored session takes a moment at start; show the plain background meanwhile.
        SessionState.Loading -> Box(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background))
        SessionState.SignedOut -> AuthNavHost()
        is SessionState.SignedIn -> MainApp()
    }
}

/** Bottom navigation on top-level screens, full-screen for detail screens. */
@Composable
private fun MainApp() {
    val navController = rememberNavController()
    val backStackEntry by navController.currentBackStackEntryAsState()
    val currentDestination = backStackEntry?.destination
    val showBottomBar = TopLevelDestination.entries.any { currentDestination.isOn(it) }

    Scaffold(
        // Each screen draws its own TopAppBar and handles the status bar inset.
        contentWindowInsets = WindowInsets(0, 0, 0, 0),
        bottomBar = {
            if (showBottomBar) {
                NavigationBar {
                    TopLevelDestination.entries.forEach { destination ->
                        val label = stringResource(destination.label)
                        NavigationBarItem(
                            selected = currentDestination.isOn(destination),
                            onClick = { navController.navigateToTopLevel(destination) },
                            icon = { Icon(painterResource(destination.icon), contentDescription = null) },
                            // One line: with large fonts a wrapped label breaks mid-word ("Dashbo/ard").
                            label = { Text(label, maxLines = 1, overflow = TextOverflow.Ellipsis) },
                        )
                    }
                }
            }
        },
    ) { innerPadding ->
        SmartStudentNavHost(
            navController = navController,
            // Consume the bottom bar's space so nested Scaffolds don't pad for the nav bar twice.
            modifier = Modifier.padding(innerPadding).consumeWindowInsets(innerPadding),
        )
    }
}

private fun NavDestination?.isOn(destination: TopLevelDestination): Boolean =
    this?.hierarchy?.any { it.hasRoute(destination.route::class) } == true
