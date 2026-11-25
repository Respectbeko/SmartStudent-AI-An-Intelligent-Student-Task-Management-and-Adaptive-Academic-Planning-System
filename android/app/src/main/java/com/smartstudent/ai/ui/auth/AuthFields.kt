package com.smartstudent.ai.ui.auth

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.text.input.InputTransformation
import androidx.compose.foundation.text.input.TextFieldState
import androidx.compose.foundation.text.input.TextObfuscationMode
import androidx.compose.foundation.text.input.maxLengthTrim
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedSecureTextField
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshotFlow
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.autofill.ContentType
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.contentType
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import com.smartstudent.ai.R
import com.smartstudent.ai.ui.common.UserMessage
import com.smartstudent.ai.ui.common.asString

/** Scrollable, centered column for the auth forms that stays above the keyboard. */
@Composable
internal fun AuthFormColumn(padding: PaddingValues, content: @Composable ColumnScope.() -> Unit) {
    Box(
        modifier = Modifier
            .fillMaxSize()
            .padding(padding)
            .consumeWindowInsets(padding)
            // Before verticalScroll: shrinks the viewport above the keyboard, so focused fields scroll into view.
            .imePadding()
            .verticalScroll(rememberScrollState()),
        contentAlignment = Alignment.TopCenter,
    ) {
        Column(
            modifier = Modifier.widthIn(max = 480.dp).fillMaxWidth().padding(24.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp),
            content = content,
        )
    }
}

@Composable
internal fun NameField(value: String, onValueChange: (String) -> Unit, error: NameError?, enabled: Boolean) {
    OutlinedTextField(
        value = value,
        onValueChange = onValueChange,
        label = { Text(stringResource(R.string.auth_field_name)) },
        singleLine = true,
        enabled = enabled,
        isError = error != null,
        supportingText = error?.let {
            {
                when (it) {
                    NameError.REQUIRED -> Text(stringResource(R.string.auth_error_name_required))
                    NameError.TOO_SHORT -> Text(
                        pluralStringResource(R.plurals.auth_error_name_too_short, AuthLimits.NAME_MIN, AuthLimits.NAME_MIN),
                    )
                    NameError.TOO_LONG -> Text(tooLong(AuthLimits.NAME_MAX))
                }
            }
        },
        keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Words, imeAction = ImeAction.Next),
        modifier = Modifier.fillMaxWidth().semantics { contentType = ContentType.PersonFullName },
    )
}

@Composable
internal fun EmailField(value: String, onValueChange: (String) -> Unit, error: EmailError?, enabled: Boolean) {
    OutlinedTextField(
        value = value,
        onValueChange = onValueChange,
        label = { Text(stringResource(R.string.auth_field_email)) },
        singleLine = true,
        enabled = enabled,
        isError = error != null,
        supportingText = error?.let {
            {
                when (it) {
                    EmailError.REQUIRED -> Text(stringResource(R.string.auth_error_email_required))
                    EmailError.INVALID -> Text(stringResource(R.string.auth_error_email_invalid))
                }
            }
        },
        keyboardOptions = KeyboardOptions(
            keyboardType = KeyboardType.Email,
            autoCorrectEnabled = false,
            imeAction = ImeAction.Next,
        ),
        modifier = Modifier.fillMaxWidth().semantics { contentType = ContentType.EmailAddress },
    )
}

/**
 * Password with a show/hide toggle. [isNewPassword] tells autofill to offer a generated password
 * and shows the length hint until there's an error.
 *
 * The text lives in a plain `remember`ed [TextFieldState], not a saveable one, so the password never
 * ends up in saved instance state. [value] only seeds it; changes go out through [onValueChange].
 */
@Composable
internal fun PasswordField(
    value: String,
    onValueChange: (String) -> Unit,
    error: PasswordError?,
    enabled: Boolean,
    isNewPassword: Boolean,
    onDone: () -> Unit,
) {
    val state = remember { TextFieldState(value) }
    val currentOnValueChange by rememberUpdatedState(onValueChange)
    LaunchedEffect(state) {
        snapshotFlow { state.text.toString() }.collect { currentOnValueChange(it) }
    }
    var visible by rememberSaveable { mutableStateOf(false) }
    OutlinedSecureTextField(
        state = state,
        label = { Text(stringResource(R.string.auth_field_password)) },
        enabled = enabled,
        isError = error != null,
        inputTransformation = InputTransformation.maxLengthTrim(AuthLimits.INPUT_HARD_CAP),
        textObfuscationMode = if (visible) TextObfuscationMode.Visible else TextObfuscationMode.RevealLastTyped,
        trailingIcon = {
            IconButton(onClick = { visible = !visible }) {
                Icon(
                    painterResource(if (visible) R.drawable.ic_visibility_off else R.drawable.ic_visibility),
                    contentDescription = stringResource(if (visible) R.string.auth_password_hide else R.string.auth_password_show),
                )
            }
        },
        supportingText = when {
            error != null -> {
                {
                    when (error) {
                        PasswordError.REQUIRED -> Text(stringResource(R.string.auth_error_password_required))
                        PasswordError.TOO_SHORT -> Text(
                            pluralStringResource(R.plurals.auth_error_password_too_short, AuthLimits.PASSWORD_MIN, AuthLimits.PASSWORD_MIN),
                        )
                        PasswordError.TOO_LONG -> Text(tooLong(AuthLimits.PASSWORD_MAX))
                    }
                }
            }
            isNewPassword -> {
                { Text(pluralStringResource(R.plurals.auth_password_hint, AuthLimits.PASSWORD_MIN, AuthLimits.PASSWORD_MIN)) }
            }
            else -> null
        },
        keyboardOptions = KeyboardOptions(
            keyboardType = KeyboardType.Password,
            autoCorrectEnabled = false,
            imeAction = ImeAction.Done,
        ),
        onKeyboardAction = { onDone() },
        modifier = Modifier
            .fillMaxWidth()
            .semantics { contentType = if (isNewPassword) ContentType.NewPassword else ContentType.Password },
    )
}

/** The last failure, read out by screen readers as soon as it appears. */
@Composable
internal fun AuthError(message: UserMessage?) {
    if (message == null) return
    Text(
        text = message.asString(),
        color = MaterialTheme.colorScheme.error,
        style = MaterialTheme.typography.bodyMedium,
        modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite },
    )
}

/** Full-width submit button with a spinner while the request runs. */
@Composable
internal fun SubmitButton(text: String, isSubmitting: Boolean, onClick: () -> Unit) {
    Button(onClick = onClick, enabled = !isSubmitting, modifier = Modifier.fillMaxWidth()) {
        if (isSubmitting) {
            CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
        } else {
            Text(text)
        }
    }
}

@Composable
private fun tooLong(max: Int): String = pluralStringResource(R.plurals.task_error_too_long, max, max)
