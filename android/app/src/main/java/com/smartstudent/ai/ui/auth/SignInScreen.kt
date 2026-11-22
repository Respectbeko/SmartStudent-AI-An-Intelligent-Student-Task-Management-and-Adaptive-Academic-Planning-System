package com.smartstudent.ai.ui.auth

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import com.smartstudent.ai.R
import com.smartstudent.ai.ui.common.UserMessage
import com.smartstudent.ai.ui.theme.SmartStudentTheme

@Composable
fun SignInRoute(
    onRegister: () -> Unit,
    viewModel: SignInViewModel = viewModel(factory = SignInViewModel.Factory),
) {
    val state by viewModel.uiState.collectAsStateWithLifecycle()
    SignInScreen(
        state = state,
        onEmailChange = viewModel::onEmailChange,
        onPasswordChange = viewModel::onPasswordChange,
        onSubmit = viewModel::submit,
        onRegister = onRegister,
    )
}

@Composable
fun SignInScreen(
    state: SignInUiState,
    onEmailChange: (String) -> Unit,
    onPasswordChange: (String) -> Unit,
    onSubmit: () -> Unit,
    onRegister: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val enabled = !state.isSubmitting
    // Leaving mid-request would leave its result nowhere to go.
    BackHandler(enabled = state.isSubmitting) {}

    Scaffold(modifier = modifier) { padding ->
        AuthFormColumn(padding) {
            Column(Modifier.padding(top = 32.dp, bottom = 8.dp)) {
                Text(
                    text = stringResource(R.string.app_name),
                    style = MaterialTheme.typography.headlineMedium,
                    color = MaterialTheme.colorScheme.primary,
                    modifier = Modifier.semantics { heading() },
                )
                Text(
                    text = stringResource(R.string.auth_sign_in_subtitle),
                    style = MaterialTheme.typography.bodyLarge,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            EmailField(state.email, onEmailChange, state.shownErrors.email, enabled)
            PasswordField(
                value = state.password,
                onValueChange = onPasswordChange,
                error = state.shownErrors.password,
                enabled = enabled,
                isNewPassword = false,
                onDone = onSubmit,
            )
            AuthError(state.error)
            SubmitButton(stringResource(R.string.auth_sign_in), state.isSubmitting, onSubmit)
            TextButton(onClick = onRegister, enabled = enabled, modifier = Modifier.fillMaxWidth()) {
                Text(stringResource(R.string.auth_go_register))
            }
        }
    }
}

@Preview(showBackground = true)
@Composable
private fun SignInPreview() {
    SmartStudentTheme {
        SignInScreen(SignInUiState(email = "ada@uni.edu"), {}, {}, {}, {})
    }
}

@Preview(showBackground = true)
@Composable
private fun SignInErrorPreview() {
    SmartStudentTheme {
        SignInScreen(
            SignInUiState(email = "ada@uni.edu", password = "wrong-password", showErrors = true, error = UserMessage.InvalidCredentials),
            {}, {}, {}, {},
        )
    }
}
