package com.smartstudent.ai.ui.common

import androidx.compose.runtime.Composable
import androidx.compose.ui.res.stringResource
import com.smartstudent.ai.R
import com.smartstudent.ai.data.AppException

/**
 * An error message for the user, kept free of Android resources so ViewModels can hold it.
 * The UI resolves it with [asString].
 */
sealed interface UserMessage {
    /** Text from the backend (FastAPI `detail`), already written for students. */
    data class Text(val text: String) : UserMessage
    data object Generic : UserMessage
    data object Network : UserMessage
    data object ServiceUnavailable : UserMessage
    data object NotFound : UserMessage
    data object ProposalsExpired : UserMessage
    data object InvalidCredentials : UserMessage
    data object EmailTaken : UserMessage
    data object SessionExpired : UserMessage

    /** The backend no longer knows the chat's conversation; the next send starts a new one. */
    data object ConversationEnded : UserMessage

    /** A suggested study plan is gone (older than 24 h, or discarded elsewhere). */
    data object PlanExpired : UserMessage

    /** The planner didn't finish within the time the app waits. */
    data object PlanTimedOut : UserMessage

    /** The planner failed without saying why. */
    data object PlanFailed : UserMessage
}

fun Throwable.toUserMessage(): UserMessage = when (this) {
    is AppException.Network -> UserMessage.Network
    is AppException.ServiceUnavailable -> userMessage?.takeIf { it.isNotBlank() }?.let(UserMessage::Text) ?: UserMessage.ServiceUnavailable
    is AppException.NotFound -> UserMessage.NotFound
    is AppException.Expired -> UserMessage.ProposalsExpired
    // The app signs out on its own; this explains why if the screen is still showing.
    is AppException.Unauthorized -> UserMessage.SessionExpired
    is AppException.Conflict -> userMessage?.takeIf { it.isNotBlank() }?.let(UserMessage::Text) ?: UserMessage.Generic
    is AppException.Server -> userMessage?.takeIf { it.isNotBlank() }?.let(UserMessage::Text) ?: UserMessage.Generic
    else -> UserMessage.Generic
}

@Composable
fun UserMessage.asString(): String = when (this) {
    is UserMessage.Text -> text
    UserMessage.Generic -> stringResource(R.string.error_generic)
    UserMessage.Network -> stringResource(R.string.error_network)
    UserMessage.ServiceUnavailable -> stringResource(R.string.error_service_unavailable)
    UserMessage.NotFound -> stringResource(R.string.error_not_found)
    UserMessage.ProposalsExpired -> stringResource(R.string.error_proposals_expired)
    UserMessage.InvalidCredentials -> stringResource(R.string.error_invalid_credentials)
    UserMessage.EmailTaken -> stringResource(R.string.error_email_taken)
    UserMessage.SessionExpired -> stringResource(R.string.error_session_expired)
    UserMessage.ConversationEnded -> stringResource(R.string.error_conversation_ended)
    UserMessage.PlanExpired -> stringResource(R.string.error_plan_expired)
    UserMessage.PlanTimedOut -> stringResource(R.string.error_plan_timed_out)
    UserMessage.PlanFailed -> stringResource(R.string.error_plan_failed)
}
