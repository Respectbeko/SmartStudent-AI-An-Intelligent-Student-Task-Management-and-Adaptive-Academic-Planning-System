package com.smartstudent.ai.data.session

import androidx.datastore.preferences.core.PreferenceDataStoreFactory
import com.smartstudent.ai.domain.model.Session
import com.smartstudent.ai.domain.model.User
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

/** The real DataStore-backed store, on a temporary file. */
class DataStoreSessionStoreTest {

    @get:Rule
    val folder = TemporaryFolder()

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val session = Session("t1", User("u1", "ada@uni.edu", "Ada Lovelace"))

    private fun store(fileName: String = "session.preferences_pb") = DataStoreSessionStore(
        PreferenceDataStoreFactory.create(scope = scope) { folder.root.resolve(fileName) },
        scope,
    )

    private fun DataStoreSessionStore.settled() = runBlocking { state.first { it != SessionState.Loading } }

    @After
    fun tearDown() = scope.cancel()

    @Test
    fun `starts signed out, and a saved session is read back`() = runBlocking {
        val store = store()
        assertEquals(SessionState.SignedOut, store.settled())

        store.save(session)

        assertEquals(SessionState.SignedIn(session), store.state.first { it is SessionState.SignedIn })
        assertEquals("t1", store.currentToken)
    }

    @Test
    fun `clear signs out`() = runBlocking {
        val store = store()
        store.save(session)

        store.clear()

        assertEquals(SessionState.SignedOut, store.state.first { it == SessionState.SignedOut })
        assertNull(store.currentToken)
    }

    @Test
    fun `clear for an old token keeps a newer session`() = runBlocking {
        val store = store()
        store.save(session.copy(accessToken = "new"))
        store.state.first { it is SessionState.SignedIn }

        store.clear(onlyToken = "old")

        assertEquals("new", store.currentToken)

        store.clear(onlyToken = "new")
        assertEquals(SessionState.SignedOut, store.state.first { it == SessionState.SignedOut })
    }
}
