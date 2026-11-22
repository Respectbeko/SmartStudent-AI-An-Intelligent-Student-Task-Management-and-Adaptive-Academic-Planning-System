package com.smartstudent.ai.ui.auth

import androidx.lifecycle.SavedStateHandle
import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.createSavedStateHandle
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import com.smartstudent.ai.data.repository.AuthRepository
import com.smartstudent.ai.di.appContainer
import com.smartstudent.ai.ui.common.UserMessage
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class RegisterUiState(
    val fullName: String = "",
    val email: String = "",
    val password: String = "",
    val showErrors: Boolean = false,
    val isSubmitting: Boolean = false,
    val error: UserMessage? = null,
) {
    val errors: RegisterErrors get() = validateRegister(fullName, email, password)
    val shownErrors: RegisterErrors get() = if (showErrors) errors else RegisterErrors()
}

/**
 * Creates an account and signs in with it. Like sign-in, success needs no navigation. Name and email
 * survive process death; the password doesn't.
 */
class RegisterViewModel(
    private val repository: AuthRepository,
    private val savedState: SavedStateHandle,
) : ViewModel() {

    private val _uiState = MutableStateFlow(
        RegisterUiState(fullName = savedState[KEY_NAME] ?: "", email = savedState[KEY_EMAIL] ?: ""),
    )
    val uiState: StateFlow<RegisterUiState> = _uiState.asStateFlow()

    fun onNameChange(value: String) = edit {
        val name = value.take(AuthLimits.INPUT_HARD_CAP)
        savedState[KEY_NAME] = name
        it.copy(fullName = name)
    }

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
                repository.register(state.fullName, state.email, state.password)
                _uiState.update { it.copy(isSubmitting = false) }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                _uiState.update { it.copy(isSubmitting = false, error = e.toAuthMessage()) }
            }
        }
    }

    private fun edit(change: (RegisterUiState) -> RegisterUiState) = _uiState.update {
        if (it.isSubmitting) it else change(it).copy(error = null)
    }

    companion object {
        private const val KEY_NAME = "register.name"
        private const val KEY_EMAIL = "register.email"

        val Factory: ViewModelProvider.Factory = viewModelFactory {
            initializer { RegisterViewModel(appContainer().authRepository, createSavedStateHandle()) }
        }
    }
}
