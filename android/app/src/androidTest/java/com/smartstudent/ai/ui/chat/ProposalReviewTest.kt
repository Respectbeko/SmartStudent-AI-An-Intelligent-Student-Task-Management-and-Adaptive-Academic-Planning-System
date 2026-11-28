package com.smartstudent.ai.ui.chat

import androidx.activity.ComponentActivity
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.ExperimentalTestApi
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performSemanticsAction
import androidx.compose.ui.test.performTextClearance
import androidx.compose.ui.test.performTextInput
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.smartstudent.ai.R
import com.smartstudent.ai.data.repository.ChatRepository
import com.smartstudent.ai.data.repository.FakeTaskRepository
import com.smartstudent.ai.domain.model.AssistantReply
import com.smartstudent.ai.domain.model.ProposedTask
import com.smartstudent.ai.ui.theme.SmartStudentTheme
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

/**
 * The review sheet for AI-proposed tasks. The app's chat has no backend yet, so this renders the
 * chat with a ViewModel whose assistant always proposes two tasks.
 */
@OptIn(ExperimentalTestApi::class)
@RunWith(AndroidJUnit4::class)
class ProposalReviewTest {

    @get:Rule
    val rule = createAndroidComposeRule<ComponentActivity>()

    private val tasks = FakeTaskRepository(latencyMillis = 0)

    private val proposingAssistant = object : ChatRepository {
        override suspend fun send(message: String, conversationId: String?, clientMessageId: String) = AssistantReply(
            conversationId = "c1",
            id = "r1",
            text = "I found two deadlines in your syllabus.",
            proposedTasks = listOf(
                ProposedTask("p1", "Lab report 1", course = "CS 302", evidence = "Lab report 1 is due on December 1."),
                ProposedTask("p2", "Midterm exam", course = "CS 302"),
            ),
        )
    }

    private fun string(id: Int, vararg args: Any) = rule.activity.getString(id, *args)
    private fun plural(id: Int, count: Int) = rule.activity.resources.getQuantityString(id, count, count)

    /**
     * Opens a proposal's editor. A tap can land while the sheet is still sliding open and miss the button (it failed
     * about 2 in 9 runs), so this presses it through its click action and waits until the editor shows the title.
     */
    private fun openEditor(title: String) {
        rule.onNodeWithContentDescription(string(R.string.proposals_edit, title)).performSemanticsAction(SemanticsActions.OnClick)
        rule.waitUntilAtLeastOneExists(hasSetTextAction() and hasText(title), timeoutMillis = 5_000)
    }

    private fun titles() = runBlocking { tasks.observeTasks().first().map { it.title } }

    @Before
    fun askTheAssistant() {
        val viewModel = ChatViewModel(proposingAssistant, tasks)
        rule.setContent {
            SmartStudentTheme { ChatRoute(viewModel = viewModel) }
        }
        rule.onNode(hasSetTextAction()).performTextInput("Add my syllabus deadlines")
        rule.onNodeWithContentDescription(string(R.string.action_send)).performClick()
        rule.waitUntilAtLeastOneExists(hasText(plural(R.plurals.chat_proposals_review, 2)), timeoutMillis = 5_000)
    }

    @Test
    fun onlyTheAcceptedProposalsAreAdded() {
        rule.onNodeWithText(plural(R.plurals.chat_proposals_review, 2)).performClick()
        rule.onNodeWithText(string(R.string.proposals_title)).assertIsDisplayed()

        rule.onNodeWithText("Midterm exam").performClick() // untick
        rule.onNodeWithText(plural(R.plurals.proposals_confirm, 1)).performSemanticsAction(SemanticsActions.OnClick)

        rule.waitUntilAtLeastOneExists(hasText(plural(R.plurals.chat_proposals_added, 1)), timeoutMillis = 5_000)
        assertTrue("Lab report 1" in titles())
        assertTrue("Midterm exam" !in titles())
    }

    @Test
    fun closingTheSheetSavesNothing() {
        val before = titles()
        rule.onNodeWithText(plural(R.plurals.chat_proposals_review, 2)).performClick()
        rule.onNodeWithText(string(R.string.action_cancel)).performClick()

        rule.waitUntilDoesNotExist(hasText(string(R.string.proposals_title)), timeoutMillis = 5_000)
        rule.onNodeWithText(plural(R.plurals.chat_proposals_review, 2)).assertIsDisplayed()
        assertEquals(before, titles())
    }

    @Test
    fun editedProposalIsSavedWithTheEdits() {
        rule.onNodeWithText(plural(R.plurals.chat_proposals_review, 2)).performClick()
        openEditor("Lab report 1")

        val titleField = hasSetTextAction() and hasText("Lab report 1")
        rule.onNode(titleField).performTextClearance()
        rule.onNodeWithText(string(R.string.task_error_title_required)).assertIsDisplayed()
        // The confirm endpoint can't take an estimate (contract v0.5), so the review has no estimate field.
        rule.onNodeWithText(string(R.string.task_field_estimate)).assertDoesNotExist()
        rule.onNode(hasSetTextAction() and hasText(string(R.string.task_field_title))).performTextInput("Lab report 1: circuits")
        // Done and confirm sit in the sheet too: press them through their click action, like openEditor.
        rule.onNodeWithText(string(R.string.action_done)).performSemanticsAction(SemanticsActions.OnClick)
        rule.waitUntilDoesNotExist(hasSetTextAction() and hasText("Lab report 1: circuits"), timeoutMillis = 5_000)

        rule.onNodeWithText(plural(R.plurals.proposals_confirm, 2)).performSemanticsAction(SemanticsActions.OnClick)

        rule.waitUntilAtLeastOneExists(hasText(plural(R.plurals.chat_proposals_added, 2)), timeoutMillis = 5_000)
        assertTrue("Lab report 1: circuits" in titles())
        assertTrue("Midterm exam" in titles())
    }

    @Test
    fun proposalWithoutTitleBlocksAdding() {
        rule.onNodeWithText(plural(R.plurals.chat_proposals_review, 2)).performClick()
        openEditor("Midterm exam")
        rule.onNode(hasSetTextAction() and hasText("Midterm exam")).performTextClearance()
        rule.onNodeWithText(string(R.string.action_done)).performClick()

        rule.onNodeWithText(string(R.string.proposals_needs_fix)).assertIsDisplayed()
        rule.onNodeWithText(plural(R.plurals.proposals_confirm, 2)).assertIsNotEnabled()
    }
}
