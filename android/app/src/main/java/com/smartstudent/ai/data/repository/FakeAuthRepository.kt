package com.smartstudent.ai.data.repository

import com.smartstudent.ai.data.AppException
import com.smartstudent.ai.data.session.SessionStore
import com.smartstudent.ai.domain.model.Session
import com.smartstudent.ai.domain.model.User
import kotlinx.coroutines.delay
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import java.util.UUID

/**
 * Accounts kept in memory until the backend's auth endpoints run (`BuildConfig.USE_BACKEND`).
 * The session is stored for real, so the whole sign-in flow works.
 *
 * Accounts are lost when the process ends. A stored session survives that, but after signing out
 * the student has to register again.
 */
class FakeAuthRepository(
    private val sessionStore: SessionStore,
    private val latencyMillis: Long = 600,
) : AuthRepository {

    private class Account(val user: User, val password: String)

    private val mutex = Mutex()
    private val accounts = mutableMapOf<String, Account>()

    override suspend fun signIn(email: String, password: String): User {
        simulateLatency()
        val account = mutex.withLock { accounts[email.key()] }
        if (account == null || account.password != password) throw AppException.Unauthorized()
        sessionStore.save(Session("fake-${UUID.randomUUID()}", account.user))
        return account.user
    }

    override suspend fun register(fullName: String, email: String, password: String): User {
        simulateLatency()
        mutex.withLock {
            if (email.key() in accounts) throw AppException.Conflict()
            val user = User(id = UUID.randomUUID().toString(), email = email.trim(), fullName = fullName.trim())
            accounts[email.key()] = Account(user, password)
        }
        return signIn(email, password)
    }

    override suspend fun signOut() = sessionStore.clear()

    private fun String.key() = trim().lowercase()

    private suspend fun simulateLatency() {
        if (latencyMillis > 0) delay(latencyMillis)
    }
}
