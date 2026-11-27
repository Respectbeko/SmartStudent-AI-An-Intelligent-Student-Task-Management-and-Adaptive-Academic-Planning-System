package com.smartstudent.ai

import androidx.compose.ui.test.ExperimentalTestApi
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.hasScrollAction
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performScrollToNode
import androidx.compose.ui.test.performTextClearance
import androidx.compose.ui.test.performTextInput
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.smartstudent.ai.testing.SessionRule
import org.junit.Rule
import org.junit.Test
import org.junit.rules.RuleChain
import org.junit.runner.RunWith

@OptIn(ExperimentalTestApi::class)
@RunWith(AndroidJUnit4::class)
class NavigationTest {

    val rule = createAndroidComposeRule<MainActivity>()

    // The main screens need a signed-in student; the rule stores one before the activity starts.
    @get:Rule
    val rules: RuleChain = RuleChain.outerRule(SessionRule.signedIn()).around(rule)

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

        rule.onNodeWithText(string(R.string.nav_documents)).performClick()
        // The ask card shows once the fake repository's list has loaded.
        rule.waitUntilAtLeastOneExists(hasText(string(R.string.documents_ask_title)), timeoutMillis = 5_000)
        rule.onNodeWithText(string(R.string.documents_ask_title)).assertIsDisplayed()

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

    @Test
    fun createdTaskAppearsInTheList() {
        rule.onNodeWithText(string(R.string.nav_tasks)).performClick()
        rule.onNodeWithContentDescription(string(R.string.tasks_add)).performClick()

        rule.onNodeWithText(string(R.string.task_field_title)).performTextInput("Write the sprint report")
        rule.onNodeWithText(string(R.string.action_save)).performClick()

        rule.waitUntilAtLeastOneExists(hasText(string(R.string.tasks_title)), timeoutMillis = 5_000)
        rule.onNode(hasScrollAction()).performScrollToNode(hasText("Write the sprint report"))
        rule.onNodeWithText("Write the sprint report").assertIsDisplayed()
    }

    @Test
    fun estimateIsSavedAndShownOnTheDetailScreen() {
        val ninetyMinutes = rule.activity.getString(R.string.plan_hours_minutes, 1, 30)
        rule.onNodeWithText(string(R.string.nav_tasks)).performClick()
        rule.onNodeWithContentDescription(string(R.string.tasks_add)).performClick()

        rule.onNodeWithText(string(R.string.task_field_title)).performTextInput("Estimated lab report")
        val estimateField = hasSetTextAction() and hasText(string(R.string.task_field_estimate))
        rule.onNode(estimateField).performScrollTo().performTextInput("90")
        rule.onNodeWithText(ninetyMinutes).assertIsDisplayed()
        rule.onNodeWithText(string(R.string.action_save)).performClick()

        rule.waitUntilAtLeastOneExists(hasText(string(R.string.tasks_title)), timeoutMillis = 5_000)
        rule.onNode(hasScrollAction()).performScrollToNode(hasText("Estimated lab report"))
        rule.onNodeWithText("Estimated lab report").performClick()
        // The detail screen loads the task first; the status row exists only once it's shown.
        rule.waitUntilAtLeastOneExists(hasText(string(R.string.task_detail_status)), timeoutMillis = 5_000)
        rule.onNodeWithText(string(R.string.task_detail_estimate)).assertIsDisplayed()
        rule.onNodeWithText(ninetyMinutes).assertIsDisplayed()
    }

    @Test
    fun backWhileSavingDoesNotCancelTheSave() {
        rule.onNodeWithText(string(R.string.nav_tasks)).performClick()
        rule.onNodeWithContentDescription(string(R.string.tasks_add)).performClick()
        rule.onNodeWithText(string(R.string.task_field_title)).performTextInput("Saved despite Back")

        // Stop the test clock so Back follows the tap one frame later. With the clock running, waiting for
        // the progress animation could take longer than the fake's 600 ms save on a slow emulator.
        rule.mainClock.autoAdvance = false
        rule.onNodeWithText(string(R.string.action_save)).performClick()
        rule.mainClock.advanceTimeByFrame() // recompose with isSaving = true
        rule.runOnUiThread { rule.activity.onBackPressedDispatcher.onBackPressed() }
        rule.mainClock.advanceTimeByFrame()
        rule.onNodeWithText(string(R.string.action_save)).assertIsDisplayed() // still on the form
        rule.onNodeWithText(string(R.string.task_edit_discard_title)).assertDoesNotExist()
        rule.mainClock.autoAdvance = true

        rule.waitUntilAtLeastOneExists(hasText(string(R.string.tasks_title)), timeoutMillis = 5_000)
        rule.onNode(hasScrollAction()).performScrollToNode(hasText("Saved despite Back"))
        rule.onNodeWithText("Saved despite Back").assertIsDisplayed()
    }

    @Test
    fun saveWithoutTitleShowsValidationError() {
        rule.onNodeWithText(string(R.string.nav_tasks)).performClick()
        rule.onNodeWithContentDescription(string(R.string.tasks_add)).performClick()

        rule.onNodeWithText(string(R.string.action_save)).performClick()

        rule.onNodeWithText(string(R.string.task_error_title_required)).assertIsDisplayed()
    }

    // The fake repository is a process-wide singleton, so tests that change data each use
    // their own sample task and never touch the ones other tests rely on.

    @Test
    fun editedTitleShowsOnDetailScreen() {
        openTaskDetail("Group project sprint review")
        rule.onNodeWithContentDescription(string(R.string.action_edit)).performClick()
        val titleField = hasText("Group project sprint review") and hasSetTextAction()
        rule.waitUntilAtLeastOneExists(titleField, timeoutMillis = 5_000)

        rule.onNode(titleField).performTextClearance()
        rule.onNodeWithText(string(R.string.task_field_title)).performTextInput("Sprint review demo")
        rule.onNodeWithText(string(R.string.action_save)).performClick()

        rule.waitUntilAtLeastOneExists(hasText(string(R.string.task_detail_title)), timeoutMillis = 5_000)
        rule.waitUntilAtLeastOneExists(hasText("Sprint review demo"), timeoutMillis = 5_000)
    }

    @Test
    fun deletedTaskLeavesTheList() {
        openTaskDetail("Essay outline")
        rule.onNodeWithContentDescription(string(R.string.action_delete)).performClick()
        // The dialog's confirm button; the top bar icon only has a content description.
        rule.onNodeWithText(string(R.string.action_delete)).performClick()

        rule.waitUntilAtLeastOneExists(hasText(string(R.string.tasks_title)), timeoutMillis = 5_000)
        rule.waitUntilDoesNotExist(hasText("Essay outline"), timeoutMillis = 5_000)
    }

    @Test
    fun chatShowsFailedMessageWhileAssistantIsUnavailable() {
        rule.onNodeWithText(string(R.string.nav_chat)).performClick()
        rule.onNodeWithText(string(R.string.chat_input_hint)).performTextInput("Hello")
        rule.onNodeWithContentDescription(string(R.string.action_send)).performClick()

        rule.waitUntilAtLeastOneExists(hasText(string(R.string.chat_not_sent)), timeoutMillis = 5_000)
        rule.onNodeWithText(string(R.string.error_service_unavailable)).assertIsDisplayed()
    }

    private fun openTaskDetail(title: String) {
        rule.onNodeWithText(string(R.string.nav_tasks)).performClick()
        rule.waitUntilAtLeastOneExists(hasText(title), timeoutMillis = 5_000)
        rule.onNode(hasScrollAction()).performScrollToNode(hasText(title))
        rule.onNodeWithText(title).performClick()
        rule.waitUntilAtLeastOneExists(hasContentDescription(string(R.string.action_edit)), timeoutMillis = 5_000)
    }
}
