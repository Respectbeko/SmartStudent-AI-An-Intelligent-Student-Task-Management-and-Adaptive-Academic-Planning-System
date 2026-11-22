package com.smartstudent.ai.domain.model

/** The signed-in student. */
data class User(
    val id: String,
    val email: String,
    val fullName: String,
)

/**
 * A signed-in session: the student's own access token plus who they are. The token is not a backend
 * secret; it's the only credential the app holds, and it stays out of backups and device transfers.
 */
data class Session(
    val accessToken: String,
    val user: User,
)
