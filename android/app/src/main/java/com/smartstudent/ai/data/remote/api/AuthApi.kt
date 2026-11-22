package com.smartstudent.ai.data.remote.api

import com.smartstudent.ai.data.remote.dto.HealthResponse
import com.smartstudent.ai.data.remote.dto.LoginRequest
import com.smartstudent.ai.data.remote.dto.RegisterRequest
import com.smartstudent.ai.data.remote.dto.TokenResponse
import com.smartstudent.ai.data.remote.dto.UserDto
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.Header
import retrofit2.http.POST

interface AuthApi {
    /** Unauthenticated connectivity check. */
    @GET("health")
    suspend fun health(): HealthResponse

    /** Returns 201 with the new user; 409 if the email is already registered. */
    @POST("auth/register")
    suspend fun register(@Body request: RegisterRequest): UserDto

    /** Returns 401 for wrong credentials. */
    @POST("auth/login")
    suspend fun login(@Body request: LoginRequest): TokenResponse

    /** [authorization] is `Bearer <token>`: sign-in calls this before the token is stored. */
    @GET("users/me")
    suspend fun me(@Header("Authorization") authorization: String): UserDto
}
