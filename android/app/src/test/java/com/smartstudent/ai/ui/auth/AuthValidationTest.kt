package com.smartstudent.ai.ui.auth

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Test

class AuthValidationTest {

    @Test
    fun `email must be present and look like an address`() {
        assertEquals(EmailError.REQUIRED, validateEmail("   "))
        assertEquals(EmailError.INVALID, validateEmail("ada"))
        assertEquals(EmailError.INVALID, validateEmail("ada@uni"))
        assertEquals(EmailError.INVALID, validateEmail("ada lovelace@uni.edu"))
        assertEquals(EmailError.INVALID, validateEmail("a".repeat(AuthLimits.EMAIL_MAX) + "@uni.edu"))
        assertNull(validateEmail(" ada@uni.edu "))
    }

    @Test
    fun `sign-in only needs some password`() {
        assertEquals(PasswordError.REQUIRED, validateSignIn("ada@uni.edu", "").password)
        assertFalse(validateSignIn("ada@uni.edu", "x").hasErrors)
    }

    @Test
    fun `register checks name, email and password length`() {
        val empty = validateRegister(" ", "", "")
        assertEquals(RegisterErrors(NameError.REQUIRED, EmailError.REQUIRED, PasswordError.REQUIRED), empty)

        val short = "x".repeat(AuthLimits.PASSWORD_MIN - 1)
        assertEquals(PasswordError.TOO_SHORT, validateRegister("Ada", "ada@uni.edu", short).password)
        assertNull(validateRegister("Ada", "ada@uni.edu", "x".repeat(AuthLimits.PASSWORD_MIN)).password)
        assertEquals(PasswordError.TOO_LONG, validateRegister("Ada", "ada@uni.edu", "x".repeat(AuthLimits.PASSWORD_MAX + 1)).password)
        assertEquals(NameError.TOO_LONG, validateRegister("x".repeat(AuthLimits.NAME_MAX + 1), "ada@uni.edu", "secret-pass").name)
        assertEquals(NameError.TOO_SHORT, validateRegister(" A ", "ada@uni.edu", "secret-pass").name)
        assertNull(validateRegister("Al", "ada@uni.edu", "secret-pass").name)
        assertFalse(validateRegister(" Ada ", "ada@uni.edu", "secret-pass").hasErrors)
    }

    @Test
    fun `password spaces count and are not trimmed`() {
        // 8 spaces are 8 characters: allowed. The backend may still refuse weak passwords (422).
        assertNull(validateRegister("Ada", "ada@uni.edu", " ".repeat(AuthLimits.PASSWORD_MIN)).password)
    }
}
