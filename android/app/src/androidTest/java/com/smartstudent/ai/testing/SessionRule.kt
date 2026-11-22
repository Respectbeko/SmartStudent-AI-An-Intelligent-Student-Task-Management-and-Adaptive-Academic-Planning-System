package com.smartstudent.ai.testing

import androidx.test.platform.app.InstrumentationRegistry
import com.smartstudent.ai.SmartStudentApplication
import com.smartstudent.ai.data.session.SessionState
import com.smartstudent.ai.domain.model.Session
import com.smartstudent.ai.domain.model.User
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import org.junit.rules.ExternalResource

/**
 * Sets the stored session before the activity starts. Put it outside the compose rule:
 * `RuleChain.outerRule(SessionRule.signedIn()).around(composeRule)`.
 */
class SessionRule private constructor(private val session: Session?) : ExternalResource() {

    override fun before() {
        val app = InstrumentationRegistry.getInstrumentation().targetContext.applicationContext as SmartStudentApplication
        val store = app.container.sessionStore
        runBlocking {
            if (session != null) store.save(session) else store.clear()
            // Wait until the app sees it, so the first screen is the expected one.
            store.state.first { state ->
                if (session != null) state == SessionState.SignedIn(session) else state == SessionState.SignedOut
            }
        }
    }

    companion object {
        fun signedIn() = SessionRule(Session("ui-test-token", User("ui-test", "student@uni.edu", "Test Student")))
        fun signedOut() = SessionRule(null)
    }
}
