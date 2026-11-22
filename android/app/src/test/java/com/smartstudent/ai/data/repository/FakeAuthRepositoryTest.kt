package com.smartstudent.ai.data.repository

import com.smartstudent.ai.data.AppException
import com.smartstudent.ai.data.session.SessionState
import com.smartstudent.ai.testing.InMemorySessionStore
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class FakeAuthRepositoryTest {

    private val store = InMemorySessionStore()
    private val repository = FakeAuthRepository(store, latencyMillis = 0)

    private suspend fun failure(block: suspend () -> Unit): Throwable = runCatching { block() }.exceptionOrNull()
        ?: throw AssertionError("Expected a failure")

    @Test
    fun `register signs in with the trimmed name and email`() = runTest {
        val user = repository.register(" Ada Lovelace ", " ada@uni.edu ", "secret-pass")

        assertEquals("Ada Lovelace", user.fullName)
        assertEquals("ada@uni.edu", user.email)
        assertEquals(user, store.session?.user)
    }

    @Test
    fun `sign out, then sign in again with the same account, ignoring email case`() = runTest {
        val user = repository.register("Ada", "ada@uni.edu", "secret-pass")
        val firstToken = store.session!!.accessToken
        repository.signOut()
        assertEquals(SessionState.SignedOut, store.state.value)

        assertEquals(user, repository.signIn("ADA@uni.edu", "secret-pass"))
        assertNotEquals(firstToken, store.session!!.accessToken)
    }

    @Test
    fun `wrong password or unknown email is Unauthorized`() = runTest {
        repository.register("Ada", "ada@uni.edu", "secret-pass")
        repository.signOut()

        assertTrue(failure { repository.signIn("ada@uni.edu", "wrong-pass") } is AppException.Unauthorized)
        assertTrue(failure { repository.signIn("bob@uni.edu", "secret-pass") } is AppException.Unauthorized)
        assertEquals(SessionState.SignedOut, store.state.value)
    }

    @Test
    fun `registering an email twice is Conflict`() = runTest {
        repository.register("Ada", "ada@uni.edu", "secret-pass")

        assertTrue(failure { repository.register("Ada 2", "Ada@Uni.edu", "other-pass") } is AppException.Conflict)
    }
}
