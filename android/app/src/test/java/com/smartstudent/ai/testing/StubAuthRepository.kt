package com.smartstudent.ai.testing

import com.smartstudent.ai.data.repository.AuthRepository
import com.smartstudent.ai.domain.model.User

/** An [AuthRepository] whose operations are lambdas; anything a test doesn't set fails loudly. */
class StubAuthRepository(
    private val signIn: suspend (email: String, password: String) -> User = { _, _ -> unexpected("signIn") },
    private val register: suspend (name: String, email: String, password: String) -> User = { _, _, _ -> unexpected("register") },
    private val signOut: suspend () -> Unit = { unexpected("signOut") },
) : AuthRepository {
    override suspend fun signIn(email: String, password: String): User = signIn.invoke(email, password)
    override suspend fun register(fullName: String, email: String, password: String): User = register.invoke(fullName, email, password)
    override suspend fun signOut() = signOut.invoke()
}

private fun unexpected(name: String): Nothing = throw AssertionError("$name was not expected in this test")
