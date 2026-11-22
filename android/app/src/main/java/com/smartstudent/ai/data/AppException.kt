package com.smartstudent.ai.data

/**
 * Failures repositories throw so ViewModels can show the right message without knowing about
 * HTTP or Retrofit. Network repositories translate their errors into these; anything else is
 * shown as the generic error.
 */
sealed class AppException(message: String? = null, cause: Throwable? = null) : Exception(message, cause) {

    /** No connection, DNS failure or timeout. */
    class Network(cause: Throwable? = null) : AppException(cause = cause)

    /** The backend or the AI service is unavailable (`503`), or the feature isn't connected yet. */
    class ServiceUnavailable(val userMessage: String? = null) : AppException(userMessage)

    /**
     * `401`: wrong email or password on sign-in, otherwise an invalid or expired token. In the second
     * case the app also signs the student out (see `UnauthorizedInterceptor`).
     */
    class Unauthorized(val userMessage: String? = null) : AppException(userMessage)

    /** `409`, e.g. an email that's already registered. */
    class Conflict(val userMessage: String? = null) : AppException(userMessage)

    /** The resource doesn't exist or isn't the caller's (`404`). */
    class NotFound : AppException()

    /** The resource has expired (`410`), e.g. AI proposals older than 24 h. */
    class Expired : AppException()

    /** Any other backend error. [userMessage] is FastAPI's `detail`, written for students. */
    class Server(
        val userMessage: String? = null,
        val code: Int? = null,
        cause: Throwable? = null,
    ) : AppException(userMessage, cause)
}
