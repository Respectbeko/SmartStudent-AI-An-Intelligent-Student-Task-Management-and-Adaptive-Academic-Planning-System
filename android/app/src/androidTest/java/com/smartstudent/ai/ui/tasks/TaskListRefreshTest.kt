package com.smartstudent.ai.ui.tasks

import androidx.activity.ComponentActivity
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasScrollToIndexAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.test.swipeDown
import androidx.compose.ui.test.swipeUp
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.smartstudent.ai.R
import com.smartstudent.ai.data.repository.sampleTasks
import com.smartstudent.ai.ui.common.UiState
import com.smartstudent.ai.ui.common.UserMessage
import com.smartstudent.ai.ui.theme.SmartStudentTheme
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import java.time.LocalDate

/** Pull to refresh on the task list: the gesture, the empty list, the TalkBack action and the failure snackbar. */
@RunWith(AndroidJUnit4::class)
class TaskListRefreshTest {

    @get:Rule
    val rule = createAndroidComposeRule<ComponentActivity>()

    private val tasks = sampleTasks(LocalDate.now())
    private var state by mutableStateOf(TaskListUiState(tasks = UiState.Success(tasks)))
    private var refreshes = 0

    private fun string(id: Int) = rule.activity.getString(id)

    private fun setContent() = rule.setContent {
        SmartStudentTheme {
            TaskListScreen(
                state = state,
                onFilterSelected = {},
                onRetry = {},
                onTaskClick = {},
                onAddTask = {},
                onRefresh = { refreshes++ },
                onRefreshErrorShown = { state = state.copy(refreshError = null) },
            )
        }
    }

    /** Swipes over the whole list: a swipe over one card is too short to pull past the refresh threshold. */
    private fun pullTheList() = rule.onNode(hasScrollToIndexAction()).performTouchInput { swipeDown() }

    @Test
    fun pullingTheListRefreshes() {
        setContent()

        pullTheList()

        rule.runOnIdle { assertEquals(1, refreshes) }
    }

    @Test
    fun anEmptyListCanBePulledToo() {
        state = TaskListUiState(tasks = UiState.Empty)
        setContent()

        rule.onNodeWithText(string(R.string.tasks_empty)).assertIsDisplayed()
        pullTheList()

        rule.runOnIdle { assertEquals(1, refreshes) }
    }

    @Test
    fun anEmptyListDoesNotScroll() {
        state = TaskListUiState(tasks = UiState.Empty)
        setContent()
        val message = rule.onNodeWithText(string(R.string.tasks_empty))
        val before = message.fetchSemanticsNode().boundsInRoot

        rule.onNode(hasScrollToIndexAction()).performTouchInput { swipeUp() }

        rule.runOnIdle { assertTrue(message.fetchSemanticsNode().boundsInRoot == before) }
    }

    /**
     * Runs the "Refresh tasks" action on the node TalkBack focuses for [text]. TalkBack's actions menu lists only the
     * focused node's actions, and it focuses merged nodes (cards, the empty message), never the bare list container.
     */
    private fun refreshThroughTalkBackOn(text: String) {
        val label = string(R.string.tasks_refresh)
        val focusable = SemanticsMatcher("TalkBack focuses it") { it.config.isMergingSemanticsOfDescendants }
        val node = rule.onNode(hasText(text) and focusable and SemanticsMatcher.keyIsDefined(SemanticsActions.CustomActions))
            .fetchSemanticsNode()
        rule.runOnIdle { node.config[SemanticsActions.CustomActions].single { it.label == label }.action() }
    }

    @Test
    fun talkBackCanRefreshFromATaskCard() {
        setContent()

        refreshThroughTalkBackOn(tasks.first().title)

        rule.runOnIdle { assertEquals(1, refreshes) }
    }

    @Test
    fun talkBackCanRefreshFromTheEmptyMessage() {
        state = TaskListUiState(tasks = UiState.Empty)
        setContent()

        refreshThroughTalkBackOn(string(R.string.tasks_empty))

        rule.runOnIdle { assertEquals(1, refreshes) }
    }

    @Test
    fun aFailedRefreshShowsWhyAndKeepsTheList() {
        setContent()

        state = state.copy(refreshError = UserMessage.Text("The server is busy, try again soon."))

        rule.onNodeWithText("The server is busy, try again soon.").assertIsDisplayed()
        rule.onNodeWithText(tasks.first().title).assertIsDisplayed()
    }
}
