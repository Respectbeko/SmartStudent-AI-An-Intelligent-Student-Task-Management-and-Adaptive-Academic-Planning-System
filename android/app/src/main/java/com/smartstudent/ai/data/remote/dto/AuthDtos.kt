package com.smartstudent.ai.data.remote.dto

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
data class RegisterRequest(
    val email: String,
    val password: String,
    @SerialName("full_name") val fullName: String,
)

@Serializable
data class LoginRequest(
    val email: String,
    val password: String,
)

/** The user's own session token. It is not a backend secret; the app stores it to authenticate requests. */
@Serializable
data class TokenResponse(
    @SerialName("access_token") val accessToken: String,
    @SerialName("token_type") val tokenType: String = "bearer",
    /** v0.3: lifetime in seconds, if the backend reports it. On any 401 the app asks the student to sign in again. */
    @SerialName("expires_in") val expiresIn: Long? = null,
)

@Serializable
data class UserDto(
    val id: String,
    val email: String,
    @SerialName("full_name") val fullName: String,
)

@Serializable
data class HealthResponse(val status: String)
