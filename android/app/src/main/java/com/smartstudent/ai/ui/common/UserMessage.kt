package com.smartstudent.ai.ui.common

import androidx.compose.runtime.Composable
import androidx.compose.ui.res.stringResource
import com.smartstudent.ai.R
import com.smartstudent.ai.data.AppException
import com.smartstudent.ai.domain.model.DocumentLimits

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

    /** The picked file can't be opened (e.g. its app took back access). */
    data object FileUnreadable : UserMessage

    /** Larger than the 10 MB upload limit (checked by the app, or `413`). */
    data object FileTooLarge : UserMessage

    /** Not a PDF, DOCX, XLSX, PNG or JPEG file (checked by the app, or `415`). */
    data object FileTypeUnsupported : UserMessage

    data object FileEmpty : UserMessage

    /** The student already has 50 documents (`409` without a text). */
    data object DocumentLimitReached : UserMessage

    /** The upload went through; the document is now being processed. */
    data object DocumentUploaded : UserMessage

    /** A document chosen for a question was deleted or isn't ready any more; the choice went back to all. */
    data object ChosenDocumentsUnavailable : UserMessage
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
    UserMessage.FileUnreadable -> stringResource(R.string.error_file_unreadable)
    UserMessage.FileTooLarge -> stringResource(R.string.error_file_too_large, DocumentLimits.MAX_FILE_BYTES / (1024 * 1024))
    UserMessage.FileTypeUnsupported -> stringResource(R.string.error_file_type_unsupported)
    UserMessage.FileEmpty -> stringResource(R.string.error_file_empty)
    UserMessage.DocumentLimitReached -> stringResource(R.string.error_document_limit, DocumentLimits.MAX_DOCUMENTS)
    UserMessage.DocumentUploaded -> stringResource(R.string.documents_uploaded)
    UserMessage.ChosenDocumentsUnavailable -> stringResource(R.string.error_chosen_documents_unavailable)
}
