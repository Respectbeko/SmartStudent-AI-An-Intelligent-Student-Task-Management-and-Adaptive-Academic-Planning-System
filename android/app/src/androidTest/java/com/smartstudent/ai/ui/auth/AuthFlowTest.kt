package com.smartstudent.ai.ui.auth

import androidx.compose.ui.test.ExperimentalTestApi
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTextInput
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.smartstudent.ai.MainActivity
import com.smartstudent.ai.R
import com.smartstudent.ai.testing.SessionRule
import org.junit.Rule
import org.junit.Test
import org.junit.rules.RuleChain
import org.junit.runner.RunWith

/**
 * Sign-in and registration on the real app, with the in-memory fake accounts (`USE_BACKEND = false`).
 * Accounts live for the whole test run, so every test registers its own email.
 */
@OptIn(ExperimentalTestApi::class)
@RunWith(AndroidJUnit4::class)
class AuthFlowTest {

    val rule = createAndroidComposeRule<MainActivity>()

    @get:Rule
    val rules: RuleChain = RuleChain.outerRule(SessionRule.signedOut()).around(rule)

    private fun string(id: Int) = rule.activity.getString(id)
    private fun uniqueEmail() = "student${System.nanoTime()}@uni.edu"

    private fun waitFor(text: String) = rule.waitUntilAtLeastOneExists(hasText(text), timeoutMillis = 5_000)

    private fun register(email: String, password: String) {
        rule.onNodeWithText(string(R.string.auth_go_register)).performClick()
        rule.onNodeWithText(string(R.string.auth_register_title)).assertIsDisplayed()
        rule.onNodeWithText(string(R.string.auth_field_name)).performTextInput("Ada Lovelace")
        rule.onNodeWithText(string(R.string.auth_field_email)).performTextInput(email)
        rule.onNodeWithText(string(R.string.auth_field_password)).performTextInput(password)
        rule.onNodeWithText(string(R.string.auth_register)).performClick()
        waitFor(string(R.string.dashboard_greeting))
    }

    private fun signOut() {
        rule.onNodeWithContentDescription(string(R.string.dashboard_sign_out)).performClick()
        rule.onNodeWithText(string(R.string.dashboard_sign_out_title)).assertIsDisplayed()
        rule.onNodeWithText(string(R.string.dashboard_sign_out)).performClick()
        waitFor(string(R.string.auth_sign_in))
    }

    private fun signIn(email: String, password: String) {
        rule.onNodeWithText(string(R.string.auth_field_email)).performTextInput(email)
        rule.onNodeWithText(string(R.string.auth_field_password)).performTextInput(password)
        rule.onNodeWithText(string(R.string.auth_sign_in)).performClick()
    }

    @Test
    fun signedOutStartsOnSignIn_andTheBottomBarIsHidden() {
        rule.onNodeWithText(string(R.string.auth_sign_in)).assertIsDisplayed()
        rule.onNodeWithText(string(R.string.nav_tasks)).assertDoesNotExist()
    }

    @Test
    fun emptySignInShowsFieldErrors() {
        rule.onNodeWithText(string(R.string.auth_sign_in)).performClick()

        rule.onNodeWithText(string(R.string.auth_error_email_required)).assertIsDisplayed()
        rule.onNodeWithText(string(R.string.auth_error_password_required)).assertIsDisplayed()
    }

    @Test
    fun registerOpensTheDashboard_signOutReturnsToSignIn_andSignInWorksAgain() {
        val email = uniqueEmail()
        register(email, "secret-pass")
        rule.onNodeWithText(string(R.string.dashboard_greeting)).assertIsDisplayed()

        signOut()

        signIn(email, "secret-pass")
        waitFor(string(R.string.dashboard_greeting))
    }

    @Test
    fun wrongPasswordShowsAnError_andStaysOnSignIn() {
        val email = uniqueEmail()
        register(email, "secret-pass")
        signOut()

        signIn(email, "wrong-pass")

        waitFor(string(R.string.error_invalid_credentials))
        rule.onNodeWithText(string(R.string.auth_sign_in)).assertIsDisplayed()
    }

    @Test
    fun registeringATakenEmailShowsAnError() {
        val email = uniqueEmail()
        register(email, "secret-pass")
        signOut()

        rule.onNodeWithText(string(R.string.auth_go_register)).performClick()
        rule.onNodeWithText(string(R.string.auth_field_name)).performTextInput("Someone Else")
        rule.onNodeWithText(string(R.string.auth_field_email)).performTextInput(email)
        rule.onNodeWithText(string(R.string.auth_field_password)).performTextInput("other-pass")
        rule.onNodeWithText(string(R.string.auth_register)).performClick()

        waitFor(string(R.string.error_email_taken))
    }

    @Test
    fun backFromRegisterReturnsToSignIn() {
        rule.onNodeWithText(string(R.string.auth_go_register)).performClick()
        rule.onNodeWithContentDescription(string(R.string.action_back)).performClick()

        rule.onNodeWithText(string(R.string.auth_sign_in)).assertIsDisplayed()
    }
}
