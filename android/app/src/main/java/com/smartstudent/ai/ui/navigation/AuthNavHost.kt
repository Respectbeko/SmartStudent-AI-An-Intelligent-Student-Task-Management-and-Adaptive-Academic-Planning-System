package com.smartstudent.ai.ui.navigation

import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.rememberNavController
import com.smartstudent.ai.ui.auth.RegisterRoute
import com.smartstudent.ai.ui.auth.SignInRoute

/**
 * Sign-in and registration, shown while nobody is signed in. Neither screen navigates on success:
 * the stored session switches the app shell to the main screens.
 */
@Composable
fun AuthNavHost(modifier: Modifier = Modifier) {
    val navController = rememberNavController()
    NavHost(navController = navController, startDestination = Route.SignIn, modifier = modifier) {
        composable<Route.SignIn> { entry ->
            SignInRoute(onRegister = { navController.navigateFrom(entry, Route.Register) })
        }
        composable<Route.Register> { entry ->
            RegisterRoute(onSignIn = { navController.popIfCurrent(entry) })
        }
    }
}
