package com.smartstudent.ai.ui.auth

import androidx.lifecycle.SavedStateHandle
import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.createSavedStateHandle
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import com.smartstudent.ai.data.AppException
import com.smartstudent.ai.data.repository.AuthRepository
import com.smartstudent.ai.di.appContainer
import com.smartstudent.ai.ui.common.UserMessage
import com.smartstudent.ai.ui.common.toUserMessage
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class SignInUiState(
    val email: String = "",
    val password: String = "",
    /** Field errors show only after the first attempt, so an empty form isn't red from the start. */
    val showErrors: Boolean = false,
    val isSubmitting: Boolean = false,
    val error: UserMessage? = null,
) {
    val errors: SignInErrors get() = validateSignIn(email, password)
    val shownErrors: SignInErrors get() = if (showErrors) errors else SignInErrors()
}

/**
 * Signs the student in. On success the stored session switches the app to the main screens, so
 * there's no navigation here. The email survives process death; the password never leaves memory.
 */
class SignInViewModel(
    private val repository: AuthRepository,
    private val savedState: SavedStateHandle,
) : ViewModel() {

    private val _uiState = MutableStateFlow(SignInUiState(email = savedState[KEY_EMAIL] ?: ""))
    val uiState: StateFlow<SignInUiState> = _uiState.asStateFlow()

    fun onEmailChange(value: String) = edit {
        val email = value.take(AuthLimits.INPUT_HARD_CAP)
        savedState[KEY_EMAIL] = email
        it.copy(email = email)
    }

    fun onPasswordChange(value: String) = edit { it.copy(password = value.take(AuthLimits.INPUT_HARD_CAP)) }

    fun submit() {
        val state = _uiState.value
        if (state.isSubmitting) return
        if (state.errors.hasErrors) {
            _uiState.update { it.copy(showErrors = true) }
            return
        }
        _uiState.update { it.copy(showErrors = true, isSubmitting = true, error = null) }
        viewModelScope.launch {
            try {
                repository.signIn(state.email, state.password)
                _uiState.update { it.copy(isSubmitting = false) }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                _uiState.update { it.copy(isSubmitting = false, error = e.toAuthMessage()) }
            }
        }
    }

    /** Fields are locked while submitting; editing clears the last error. */
    private fun edit(change: (SignInUiState) -> SignInUiState) = _uiState.update {
        if (it.isSubmitting) it else change(it).copy(error = null)
    }

    companion object {
        private const val KEY_EMAIL = "signIn.email"

        val Factory: ViewModelProvider.Factory = viewModelFactory {
            initializer { SignInViewModel(appContainer().authRepository, createSavedStateHandle()) }
        }
    }
}

/** Auth-specific wording for `401` and `409`; everything else as on other screens. */
internal fun Throwable.toAuthMessage(): UserMessage = when (this) {
    is AppException.Unauthorized -> UserMessage.InvalidCredentials
    is AppException.Conflict -> UserMessage.EmailTaken
    else -> toUserMessage()
}
