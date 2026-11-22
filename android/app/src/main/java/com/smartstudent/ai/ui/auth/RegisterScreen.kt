package com.smartstudent.ai.ui.auth

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.tooling.preview.Preview
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import com.smartstudent.ai.R
import com.smartstudent.ai.ui.common.UserMessage
import com.smartstudent.ai.ui.theme.SmartStudentTheme

@Composable
fun RegisterRoute(
    onSignIn: () -> Unit,
    viewModel: RegisterViewModel = viewModel(factory = RegisterViewModel.Factory),
) {
    val state by viewModel.uiState.collectAsStateWithLifecycle()
    RegisterScreen(
        state = state,
        onNameChange = viewModel::onNameChange,
        onEmailChange = viewModel::onEmailChange,
        onPasswordChange = viewModel::onPasswordChange,
        onSubmit = viewModel::submit,
        onSignIn = onSignIn,
    )
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun RegisterScreen(
    state: RegisterUiState,
    onNameChange: (String) -> Unit,
    onEmailChange: (String) -> Unit,
    onPasswordChange: (String) -> Unit,
    onSubmit: () -> Unit,
    onSignIn: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val enabled = !state.isSubmitting
    BackHandler(enabled = state.isSubmitting) {}

    Scaffold(
        modifier = modifier,
        topBar = {
            TopAppBar(
                title = { Text(stringResource(R.string.auth_register_title)) },
                navigationIcon = {
                    IconButton(onClick = onSignIn, enabled = enabled) {
                        Icon(painterResource(R.drawable.ic_arrow_back), contentDescription = stringResource(R.string.action_back))
                    }
                },
            )
        },
    ) { padding ->
        AuthFormColumn(padding) {
            Text(
                text = stringResource(R.string.auth_register_subtitle),
                style = MaterialTheme.typography.bodyLarge,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            NameField(state.fullName, onNameChange, state.shownErrors.name, enabled)
            EmailField(state.email, onEmailChange, state.shownErrors.email, enabled)
            PasswordField(
                value = state.password,
                onValueChange = onPasswordChange,
                error = state.shownErrors.password,
                enabled = enabled,
                isNewPassword = true,
                onDone = onSubmit,
            )
            AuthError(state.error)
            SubmitButton(stringResource(R.string.auth_register), state.isSubmitting, onSubmit)
            TextButton(onClick = onSignIn, enabled = enabled, modifier = Modifier.fillMaxWidth()) {
                Text(stringResource(R.string.auth_go_sign_in))
            }
        }
    }
}

@Preview(showBackground = true)
@Composable
private fun RegisterPreview() {
    SmartStudentTheme {
        RegisterScreen(RegisterUiState(fullName = "Ada Lovelace"), {}, {}, {}, {}, {})
    }
}

@Preview(showBackground = true)
@Composable
private fun RegisterErrorPreview() {
    SmartStudentTheme {
        RegisterScreen(
            RegisterUiState(email = "ada@", password = "short", showErrors = true, error = UserMessage.EmailTaken),
            {}, {}, {}, {}, {},
        )
    }
}
