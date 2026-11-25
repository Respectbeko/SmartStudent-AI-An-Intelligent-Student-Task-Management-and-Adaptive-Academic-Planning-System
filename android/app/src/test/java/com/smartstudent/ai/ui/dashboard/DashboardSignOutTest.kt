package com.smartstudent.ai.ui.dashboard

import com.smartstudent.ai.testing.MainDispatcherRule
import com.smartstudent.ai.testing.StubAuthRepository
import com.smartstudent.ai.testing.StubStudyPlanRepository
import com.smartstudent.ai.testing.StubTaskRepository
import com.smartstudent.ai.ui.common.UserMessage
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Rule
import org.junit.Test
import java.io.IOException

class DashboardSignOutTest {

    @get:Rule
    val mainDispatcherRule = MainDispatcherRule()

    @Test
    fun `sign out goes through the auth repository`() {
        var signOuts = 0
        val viewModel = DashboardViewModel(StubTaskRepository(), StubAuthRepository(signOut = { signOuts++ }), StubStudyPlanRepository())

        viewModel.signOut()

        assertEquals(1, signOuts)
        assertNull(viewModel.signOutError.value)
    }

    @Test
    fun `a failed sign out is shown, not swallowed, and can be dismissed`() {
        val viewModel = DashboardViewModel(StubTaskRepository(), StubAuthRepository(signOut = { throw IOException("disk full") }), StubStudyPlanRepository())

        viewModel.signOut()
        assertEquals(UserMessage.Generic, viewModel.signOutError.value)

        viewModel.dismissSignOutError()
        assertNull(viewModel.signOutError.value)
    }
}
