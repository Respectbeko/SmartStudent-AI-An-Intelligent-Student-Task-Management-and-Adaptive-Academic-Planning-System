package com.smartstudent.ai.ui.plan

import androidx.compose.ui.test.ExperimentalTestApi
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsEnabled
import androidx.compose.ui.test.hasAnyAncestor
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isDialog
import androidx.compose.ui.test.junit4.v2.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.smartstudent.ai.MainActivity
import com.smartstudent.ai.R
import com.smartstudent.ai.data.repository.FakeStudyPlanRepository
import com.smartstudent.ai.testing.SessionRule
import org.junit.Rule
import org.junit.Test
import org.junit.rules.RuleChain
import org.junit.runner.RunWith
import java.time.DayOfWeek
import java.time.format.TextStyle
import java.util.Locale

/**
 * The study-plan journey against the fake repositories: create a plan, wait for the planner, then confirm or
 * discard the suggestion, and edit free times. The fakes live as long as the app process, so a plan or free
 * time from an earlier test may already be there; the tests don't depend on an empty start.
 */
@OptIn(ExperimentalTestApi::class)
@RunWith(AndroidJUnit4::class)
class StudyPlanFlowTest {

    val rule = createAndroidComposeRule<MainActivity>()

    @get:Rule
    val rules: RuleChain = RuleChain.outerRule(SessionRule.signedIn()).around(rule)

    private fun string(id: Int) = rule.activity.getString(id)

    /** The fake planner polls every 2 s and answers on the third poll, with 600 ms latency per call. */
    private val plannerTimeout = 30_000L

    private fun createSuggestedPlan() {
        rule.onNodeWithText(string(R.string.nav_plan)).performClick()
        rule.waitUntilAtLeastOneExists(hasContentDescription(string(R.string.plan_new)), timeoutMillis = 5_000)
        rule.onNodeWithContentDescription(string(R.string.plan_new)).performClick()

        rule.onNodeWithText(string(R.string.plan_create_title)).assertIsDisplayed()
        rule.onNodeWithText(string(R.string.plan_create_start)).performClick()

        rule.waitUntilAtLeastOneExists(hasText(string(R.string.plan_proposal_title)), timeoutMillis = plannerTimeout)
        rule.onNodeWithText(FakeStudyPlanRepository.SAMPLE_SUMMARY).assertIsDisplayed()
    }

    @Test
    fun aConfirmedSuggestionBecomesTheStudyPlan() {
        createSuggestedPlan()

        rule.onNodeWithText(string(R.string.plan_confirm)).performClick()

        rule.waitUntilAtLeastOneExists(hasText(string(R.string.plan_notice_confirmed)), timeoutMillis = 5_000)
        rule.onNodeWithText(string(R.string.plan_proposal_title)).assertDoesNotExist()
        rule.onNodeWithText(FakeStudyPlanRepository.SAMPLE_SUMMARY).assertIsDisplayed()
        rule.onNodeWithContentDescription(string(R.string.plan_new)).assertIsDisplayed()
    }

    @Test
    fun aDiscardedSuggestionAsksFirstAndLeavesNothingToReview() {
        createSuggestedPlan()

        rule.onNodeWithText(string(R.string.action_discard)).performClick()
        rule.onNodeWithText(string(R.string.plan_discard_title)).assertIsDisplayed()
        // The dialog's own Discard button, not the one in the bottom bar.
        rule.onNode(hasText(string(R.string.action_discard)) and hasAnyAncestor(isDialog())).performClick()

        rule.waitUntilAtLeastOneExists(hasText(string(R.string.plan_notice_discarded)), timeoutMillis = 5_000)
        rule.onNodeWithText(string(R.string.plan_proposal_title)).assertDoesNotExist()
        rule.onNodeWithContentDescription(string(R.string.plan_new)).assertIsDisplayed()
    }

    @Test
    fun freeTimesCanBeAddedAndSaved() {
        rule.onNodeWithText(string(R.string.nav_plan)).performClick()
        rule.onNodeWithContentDescription(string(R.string.plan_free_times)).performClick()

        val sunday = DayOfWeek.SUNDAY.getDisplayName(TextStyle.FULL, Locale.getDefault())
        val addLabel = rule.activity.getString(R.string.availability_add_for, sunday)
        rule.waitUntilAtLeastOneExists(hasContentDescription(addLabel), timeoutMillis = 5_000)
        rule.onNodeWithContentDescription(addLabel).performClick()
        rule.onNodeWithText(rule.activity.getString(R.string.availability_add_title, sunday)).assertIsDisplayed()
        rule.onNode(hasText(string(R.string.availability_add)) and hasAnyAncestor(isDialog())).performClick()

        rule.onNodeWithText(string(R.string.action_save)).assertIsEnabled().performClick()

        rule.waitUntilAtLeastOneExists(hasText(string(R.string.plan_title)), timeoutMillis = 5_000)
    }
}
