package com.smartstudent.ai.data.repository

import com.smartstudent.ai.data.AppException
import com.smartstudent.ai.data.remote.NetworkModule
import com.smartstudent.ai.data.remote.api.AuthApi
import com.smartstudent.ai.data.remote.apiCall
import com.smartstudent.ai.data.remote.dto.LoginRequest
import com.smartstudent.ai.data.remote.dto.RegisterRequest
import com.smartstudent.ai.data.remote.dto.UserDto
import com.smartstudent.ai.data.session.SessionStore
import com.smartstudent.ai.domain.model.Session
import com.smartstudent.ai.domain.model.User
import kotlinx.serialization.json.Json

/**
 * Signing in, registering and signing out. A successful sign-in or registration stores the session,
 * and the app shell switches to the signed-in screens by observing [SessionStore.state].
 *
 * Failures are [AppException]s: [AppException.Unauthorized] for a wrong email or password,
 * [AppException.Conflict] for an email that's already registered.
 */
interface AuthRepository {
    suspend fun signIn(email: String, password: String): User

    /** Creates the account, then signs in with it. */
    suspend fun register(fullName: String, email: String, password: String): User

    suspend fun signOut()
}

/**
 * Person J's backend: `auth/login` (JSON, contract v0.3) → token, then `users/me` for the profile.
 * There's no logout endpoint; signing out forgets the token on this device.
 */
class NetworkAuthRepository(
    private val api: AuthApi,
    private val sessionStore: SessionStore,
    private val json: Json = NetworkModule.json,
) : AuthRepository {

    override suspend fun signIn(email: String, password: String): User {
        val token = apiCall(json) { api.login(LoginRequest(email.trim(), password)) }.accessToken
        val user = apiCall(json) { api.me("Bearer $token") }.toUser()
        sessionStore.save(Session(token, user))
        return user
    }

    override suspend fun register(fullName: String, email: String, password: String): User {
        apiCall(json) { api.register(RegisterRequest(email.trim(), password, fullName.trim())) }
        return signIn(email, password)
    }

    override suspend fun signOut() = sessionStore.clear()
}

internal fun UserDto.toUser() = User(id = id, email = email, fullName = fullName)
