package com.smartstudent.ai

import androidx.compose.ui.test.ExperimentalTestApi
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

@OptIn(ExperimentalTestApi::class)
@RunWith(AndroidJUnit4::class)
class NavigationTest {

    @get:Rule
    val rule = createAndroidComposeRule<MainActivity>()

    private fun string(id: Int) = rule.activity.getString(id)

    @Test
    fun startsOnDashboard() {
        rule.onNodeWithText(string(R.string.dashboard_greeting)).assertIsDisplayed()
    }

    @Test
    fun bottomBarSwitchesBetweenTopLevelScreens() {
        rule.onNodeWithText(string(R.string.nav_tasks)).performClick()
        rule.onNodeWithText(string(R.string.tasks_title)).assertIsDisplayed()

        rule.onNodeWithText(string(R.string.nav_chat)).performClick()
        rule.onNodeWithText(string(R.string.chat_title)).assertIsDisplayed()

        rule.onNodeWithText(string(R.string.nav_dashboard)).performClick()
        rule.onNodeWithText(string(R.string.dashboard_greeting)).assertIsDisplayed()
    }

    @Test
    fun taskOpensDetailAndBackReturnsToList() {
        rule.onNodeWithText(string(R.string.nav_tasks)).performClick()
        rule.waitUntilAtLeastOneExists(hasText("Database normalization quiz"), timeoutMillis = 5_000)
        rule.onNodeWithText("Database normalization quiz").performClick()

        rule.onNodeWithText(string(R.string.task_detail_title)).assertIsDisplayed()

        rule.onNodeWithContentDescription(string(R.string.action_back)).performClick()
        rule.onNodeWithText(string(R.string.tasks_title)).assertIsDisplayed()
    }
}
