package com.smartstudent.ai.ui.auth

/**
 * App-side limits for the auth forms. The backend may enforce its own rules; its `422` message is
 * shown then.
 */
object AuthLimits {
    const val PASSWORD_MIN = 8
    const val PASSWORD_MAX = 128
    /** Matches the backend's `full_name` rule (Person J, 2026-11-24). */
    const val NAME_MIN = 2
    const val NAME_MAX = 100
    const val EMAIL_MAX = 254

    /** Typing stops here, like the task form, so a huge paste can't bloat the saved state. */
    const val INPUT_HARD_CAP = 1_000
}

enum class EmailError { REQUIRED, INVALID }
enum class PasswordError { REQUIRED, TOO_SHORT, TOO_LONG }
enum class NameError { REQUIRED, TOO_SHORT, TOO_LONG }

data class SignInErrors(val email: EmailError? = null, val password: PasswordError? = null) {
    val hasErrors: Boolean get() = email != null || password != null
}

data class RegisterErrors(
    val name: NameError? = null,
    val email: EmailError? = null,
    val password: PasswordError? = null,
) {
    val hasErrors: Boolean get() = name != null || email != null || password != null
}

// Deliberately loose: something@something.tld. The backend has the final say.
private val EMAIL_PATTERN = Regex("^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$")

fun validateEmail(email: String): EmailError? {
    val trimmed = email.trim()
    return when {
        trimmed.isEmpty() -> EmailError.REQUIRED
        trimmed.length > AuthLimits.EMAIL_MAX || !EMAIL_PATTERN.matches(trimmed) -> EmailError.INVALID
        else -> null
    }
}

/** Sign-in only checks that a password was entered: older accounts may predate today's rules. */
fun validateSignIn(email: String, password: String) = SignInErrors(
    email = validateEmail(email),
    password = if (password.isEmpty()) PasswordError.REQUIRED else null,
)

/** Passwords aren't trimmed: spaces are allowed and count. */
fun validateRegister(fullName: String, email: String, password: String) = RegisterErrors(
    name = when {
        fullName.isBlank() -> NameError.REQUIRED
        fullName.trim().length < AuthLimits.NAME_MIN -> NameError.TOO_SHORT
        fullName.trim().length > AuthLimits.NAME_MAX -> NameError.TOO_LONG
        else -> null
    },
    email = validateEmail(email),
    password = when {
        password.isEmpty() -> PasswordError.REQUIRED
        password.length < AuthLimits.PASSWORD_MIN -> PasswordError.TOO_SHORT
        password.length > AuthLimits.PASSWORD_MAX -> PasswordError.TOO_LONG
        else -> null
    },
)
