package com.smartstudent.ai.ui.auth

import androidx.lifecycle.SavedStateHandle
import com.smartstudent.ai.data.AppException
import com.smartstudent.ai.domain.model.User
import com.smartstudent.ai.testing.MainDispatcherRule
import com.smartstudent.ai.testing.StubAuthRepository
import com.smartstudent.ai.ui.common.UserMessage
import kotlinx.coroutines.CompletableDeferred
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test

class AuthViewModelTest {

    @get:Rule
    val mainDispatcherRule = MainDispatcherRule()

    private val ada = User("u1", "ada@uni.edu", "Ada Lovelace")

    // --- Sign-in

    @Test
    fun `field errors appear only after the first attempt, and nothing is sent`() {
        val viewModel = SignInViewModel(StubAuthRepository(), SavedStateHandle())
        assertFalse(viewModel.uiState.value.shownErrors.hasErrors)

        viewModel.submit()

        val errors = viewModel.uiState.value.shownErrors
        assertEquals(EmailError.REQUIRED, errors.email)
        assertEquals(PasswordError.REQUIRED, errors.password)
    }

    @Test
    fun `valid sign-in calls the repository with what was typed`() {
        var sent: Pair<String, String>? = null
        val viewModel = SignInViewModel(StubAuthRepository(signIn = { e, p -> sent = e to p; ada }), SavedStateHandle())

        viewModel.onEmailChange("ada@uni.edu")
        viewModel.onPasswordChange("secret-pass")
        viewModel.submit()

        assertEquals("ada@uni.edu" to "secret-pass", sent)
        assertFalse(viewModel.uiState.value.isSubmitting)
        assertNull(viewModel.uiState.value.error)
    }

    @Test
    fun `wrong password shows the credentials message, and editing clears it`() {
        val viewModel = SignInViewModel(StubAuthRepository(signIn = { _, _ -> throw AppException.Unauthorized("Incorrect username") }), SavedStateHandle())
        viewModel.onEmailChange("ada@uni.edu")
        viewModel.onPasswordChange("wrong-pass")

        viewModel.submit()
        assertEquals(UserMessage.InvalidCredentials, viewModel.uiState.value.error)

        viewModel.onPasswordChange("wrong-pass2")
        assertNull(viewModel.uiState.value.error)
    }

    @Test
    fun `no connection shows the network message`() {
        val viewModel = SignInViewModel(StubAuthRepository(signIn = { _, _ -> throw AppException.Network() }), SavedStateHandle())
        viewModel.onEmailChange("ada@uni.edu")
        viewModel.onPasswordChange("secret-pass")

        viewModel.submit()

        assertEquals(UserMessage.Network, viewModel.uiState.value.error)
    }

    @Test
    fun `while signing in, fields are locked and a second submit is ignored`() {
        val response = CompletableDeferred<User>()
        var calls = 0
        val viewModel = SignInViewModel(StubAuthRepository(signIn = { _, _ -> calls++; response.await() }), SavedStateHandle())
        viewModel.onEmailChange("ada@uni.edu")
        viewModel.onPasswordChange("secret-pass")

        viewModel.submit()
        viewModel.submit()
        viewModel.onEmailChange("changed@uni.edu")

        val state = viewModel.uiState.value
        assertTrue(state.isSubmitting)
        assertEquals("ada@uni.edu", state.email)
        assertEquals(1, calls)

        response.complete(ada)
        assertFalse(viewModel.uiState.value.isSubmitting)
    }

    @Test
    fun `the email survives process death, the password does not`() {
        val handle = SavedStateHandle()
        SignInViewModel(StubAuthRepository(), handle).apply {
            onEmailChange("ada@uni.edu")
            onPasswordChange("secret-pass")
        }

        val restored = SignInViewModel(StubAuthRepository(), handle).uiState.value

        assertEquals("ada@uni.edu", restored.email)
        assertEquals("", restored.password)
        assertTrue(handle.keys().none { handle.get<Any>(it) == "secret-pass" })
    }

    // --- Register

    private fun RegisterViewModel.fill(name: String = "Ada Lovelace", email: String = "ada@uni.edu", password: String = "secret-pass") {
        onNameChange(name)
        onEmailChange(email)
        onPasswordChange(password)
    }

    @Test
    fun `register validates before sending`() {
        val viewModel = RegisterViewModel(StubAuthRepository(), SavedStateHandle())
        viewModel.fill(password = "short")

        viewModel.submit()

        assertEquals(PasswordError.TOO_SHORT, viewModel.uiState.value.shownErrors.password)
        assertFalse(viewModel.uiState.value.isSubmitting)
    }

    @Test
    fun `register sends name, email and password`() {
        var sent: Triple<String, String, String>? = null
        val viewModel = RegisterViewModel(StubAuthRepository(register = { n, e, p -> sent = Triple(n, e, p); ada }), SavedStateHandle())
        viewModel.fill()

        viewModel.submit()

        assertEquals(Triple("Ada Lovelace", "ada@uni.edu", "secret-pass"), sent)
        assertNull(viewModel.uiState.value.error)
    }

    @Test
    fun `a taken email shows its own message`() {
        val viewModel = RegisterViewModel(StubAuthRepository(register = { _, _, _ -> throw AppException.Conflict("Email already registered") }), SavedStateHandle())
        viewModel.fill()

        viewModel.submit()

        assertEquals(UserMessage.EmailTaken, viewModel.uiState.value.error)
    }

    @Test
    fun `the backend's validation message is shown as is`() {
        val viewModel = RegisterViewModel(
            StubAuthRepository(register = { _, _, _ -> throw AppException.Server("Password is too common", 422) }),
            SavedStateHandle(),
        )
        viewModel.fill()

        viewModel.submit()

        assertEquals(UserMessage.Text("Password is too common"), viewModel.uiState.value.error)
    }

    @Test
    fun `name and email survive process death, the password does not`() {
        val handle = SavedStateHandle()
        RegisterViewModel(StubAuthRepository(), handle).fill()

        val restored = RegisterViewModel(StubAuthRepository(), handle).uiState.value

        assertEquals("Ada Lovelace", restored.fullName)
        assertEquals("ada@uni.edu", restored.email)
        assertEquals("", restored.password)
    }

    @Test
    fun `huge pastes stop at the input cap`() {
        val viewModel = RegisterViewModel(StubAuthRepository(), SavedStateHandle())
        val huge = "x".repeat(AuthLimits.INPUT_HARD_CAP + 500)

        viewModel.fill(name = huge, email = huge, password = huge)

        val state = viewModel.uiState.value
        assertEquals(AuthLimits.INPUT_HARD_CAP, state.fullName.length)
        assertEquals(AuthLimits.INPUT_HARD_CAP, state.email.length)
        assertEquals(AuthLimits.INPUT_HARD_CAP, state.password.length)
    }
}
