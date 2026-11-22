package com.smartstudent.ai.ui.tasks.detail

import androidx.activity.ComponentActivity
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.v2.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.smartstudent.ai.R
import com.smartstudent.ai.data.repository.sampleTasks
import com.smartstudent.ai.ui.common.UiState
import com.smartstudent.ai.ui.theme.SmartStudentTheme
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import java.time.LocalDate

/** The delete confirmation must not outlive the task it asks about. */
@RunWith(AndroidJUnit4::class)
class TaskDetailDeleteDialogTest {

    @get:Rule
    val rule = createAndroidComposeRule<ComponentActivity>()

    private val task = sampleTasks(LocalDate.now()).first()
    private var state by mutableStateOf(TaskDetailUiState(task = UiState.Success(task)))
    private var deletes = 0

    private fun string(id: Int, vararg args: Any) = rule.activity.getString(id, *args)

    private fun setContent() = rule.setContent {
        SmartStudentTheme {
            TaskDetailScreen(
                state = state,
                onBack = {},
                onRetry = {},
                onEdit = {},
                onSetStatus = {},
                onDelete = { deletes++ },
                onActionErrorShown = {},
            )
        }
    }

    private fun openDialog() {
        rule.onNodeWithContentDescription(string(R.string.action_delete)).performClick()
        rule.onNodeWithText(string(R.string.task_delete_message, task.title)).assertIsDisplayed()
    }

    @Test
    fun dialogClosesWhenTheTaskDisappears_andStaysClosedIfItComesBack() {
        setContent()
        openDialog()

        state = state.copy(task = UiState.Empty)
        rule.waitForIdle()
        rule.onNodeWithText(string(R.string.task_delete_title)).assertDoesNotExist()

        state = state.copy(task = UiState.Success(task))
        rule.waitForIdle()
        rule.onNodeWithText(string(R.string.task_delete_title)).assertDoesNotExist()
        assertEquals(0, deletes)
    }

    @Test
    fun dialogSurvivesAReload() {
        setContent()
        openDialog()

        state = state.copy(task = UiState.Loading)
        rule.waitForIdle()
        rule.onNodeWithText(string(R.string.task_delete_title)).assertDoesNotExist()

        state = state.copy(task = UiState.Success(task))
        rule.onNodeWithText(string(R.string.task_delete_message, task.title)).assertIsDisplayed()
        rule.onNodeWithText(string(R.string.action_delete)).performClick()
        assertEquals(1, deletes)
    }
}
