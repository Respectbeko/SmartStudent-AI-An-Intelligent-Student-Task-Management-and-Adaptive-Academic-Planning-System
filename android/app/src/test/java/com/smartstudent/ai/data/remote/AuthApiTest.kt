package com.smartstudent.ai.data.remote

import com.smartstudent.ai.data.AppException
import com.smartstudent.ai.data.remote.api.AuthApi
import com.smartstudent.ai.data.repository.NetworkAuthRepository
import com.smartstudent.ai.data.session.SessionState
import com.smartstudent.ai.data.session.currentToken
import com.smartstudent.ai.domain.model.Session
import com.smartstudent.ai.domain.model.User
import com.smartstudent.ai.testing.InMemorySessionStore
import kotlinx.coroutines.test.runTest
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Before
import org.junit.Test
import retrofit2.create
import java.util.concurrent.TimeUnit

/**
 * The sign-in and registration flow against a mock backend: what is sent, what is stored, how
 * errors are translated, and how a rejected token signs the student out.
 */
class AuthApiTest {

    private val server = MockWebServer()
    private val sessionStore = InMemorySessionStore()
    private val rejectedTokens = mutableListOf<String>()
    private lateinit var repository: NetworkAuthRepository
    private lateinit var retrofit: retrofit2.Retrofit

    private val userJson = """{"id":"u1","email":"ada@uni.edu","full_name":"Ada Lovelace"}"""

    @Before
    fun setUp() {
        server.start()
        retrofit = NetworkModule.createRetrofit(
            baseUrl = server.url("/api/v1/").toString(),
            tokenProvider = { sessionStore.currentToken },
            enableLogging = false,
            onUnauthorized = { rejectedTokens += it },
        )
        repository = NetworkAuthRepository(retrofit.create<AuthApi>(), sessionStore)
    }

    @After
    fun tearDown() = server.close()

    private fun enqueue(code: Int, body: String = "") = server.enqueue(
        MockResponse.Builder().code(code).addHeader("Content-Type", "application/json").body(body).build(),
    )

    private suspend fun expectFailure(block: suspend () -> Unit): AppException {
        try {
            block()
        } catch (e: AppException) {
            return e
        }
        fail("Expected an AppException")
        throw AssertionError()
    }

    @Test
    fun `sign-in posts json credentials, fetches the profile with the new token and stores the session`() = runTest {
        enqueue(200, """{"access_token":"t1","token_type":"bearer"}""")
        enqueue(200, userJson)

        val user = repository.signIn(" ada@uni.edu ", "secret-pass")

        val login = server.takeRequest()
        assertEquals("POST", login.method)
        assertEquals("/api/v1/auth/login", login.target)
        assertEquals("""{"email":"ada@uni.edu","password":"secret-pass"}""", login.body?.utf8())
        assertNull(login.headers["Authorization"])

        val me = server.takeRequest()
        assertEquals("/api/v1/users/me", me.target)
        assertEquals("Bearer t1", me.headers["Authorization"])

        val expected = User("u1", "ada@uni.edu", "Ada Lovelace")
        assertEquals(expected, user)
        assertEquals(SessionState.SignedIn(Session("t1", expected)), sessionStore.state.value)
    }

    @Test
    fun `wrong password is Unauthorized, stores nothing and is not treated as an expired session`() = runTest {
        enqueue(401, """{"detail":"Incorrect email or password"}""")

        val error = expectFailure { repository.signIn("ada@uni.edu", "nope") }

        assertTrue(error is AppException.Unauthorized)
        assertEquals("Incorrect email or password", (error as AppException.Unauthorized).userMessage)
        assertEquals(SessionState.SignedOut, sessionStore.state.value)
        assertTrue(rejectedTokens.isEmpty())
    }

    @Test
    fun `register creates the account, then signs in`() = runTest {
        enqueue(201, userJson)
        enqueue(200, """{"access_token":"t2"}""")
        enqueue(200, userJson)

        repository.register(" Ada Lovelace ", "ada@uni.edu", "secret-pass")

        val register = server.takeRequest()
        assertEquals("/api/v1/auth/register", register.target)
        assertEquals("""{"email":"ada@uni.edu","password":"secret-pass","full_name":"Ada Lovelace"}""", register.body?.utf8())
        assertEquals("/api/v1/auth/login", server.takeRequest().target)
        assertEquals("/api/v1/users/me", server.takeRequest().target)
        assertEquals("t2", sessionStore.session?.accessToken)
    }

    @Test
    fun `an email that's taken is Conflict and nothing is signed in`() = runTest {
        enqueue(409, """{"detail":"Email already registered"}""")

        val error = expectFailure { repository.register("Ada", "ada@uni.edu", "secret-pass") }

        assertTrue(error is AppException.Conflict)
        assertEquals(1, server.requestCount)
        assertEquals(SessionState.SignedOut, sessionStore.state.value)
    }

    @Test
    fun `422 validation errors keep the backend's message`() = runTest {
        enqueue(422, """{"detail":[{"loc":["body","password"],"msg":"Password is too common","type":"value_error"}]}""")

        val error = expectFailure { repository.register("Ada", "ada@uni.edu", "password1") }

        assertEquals("Password is too common", (error as AppException.Server).userMessage)
        assertEquals(422, error.code)
    }

    @Test
    fun `503 and other codes map to the matching AppException`() = runTest {
        enqueue(503, """{"detail":"Maintenance until 14:00"}""")
        val unavailable = expectFailure { repository.signIn("ada@uni.edu", "secret-pass") }
        assertEquals("Maintenance until 14:00", (unavailable as AppException.ServiceUnavailable).userMessage)

        enqueue(500)
        val server500 = expectFailure { repository.signIn("ada@uni.edu", "secret-pass") }
        assertEquals(500, (server500 as AppException.Server).code)
        assertNull(server500.userMessage)
    }

    @Test
    fun `no connection is a Network error`() = runTest {
        server.close()

        val error = expectFailure { repository.signIn("ada@uni.edu", "secret-pass") }

        assertTrue(error is AppException.Network)
    }

    @Test
    fun `a 401 on an authenticated request reports the token that was sent`() = runTest {
        sessionStore.save(Session("old-token", User("u1", "ada@uni.edu", "Ada")))
        enqueue(401, """{"detail":"Token expired"}""")

        expectFailure { apiCall { retrofit.create<AuthApi>().health() } }

        assertEquals("Bearer old-token", server.takeRequest().headers["Authorization"])
        assertEquals(listOf("old-token"), rejectedTokens)
    }

    @Test
    fun `an explicit Authorization header is not replaced by the stored token`() = runTest {
        sessionStore.save(Session("stored", User("u1", "ada@uni.edu", "Ada")))
        enqueue(200, userJson)

        retrofit.create<AuthApi>().me("Bearer explicit")

        assertEquals("Bearer explicit", server.takeRequest(5, TimeUnit.SECONDS)?.headers?.get("Authorization"))
    }

    @Test
    fun `sign-out forgets the session`() = runTest {
        sessionStore.save(Session("t1", User("u1", "ada@uni.edu", "Ada")))

        repository.signOut()

        assertEquals(SessionState.SignedOut, sessionStore.state.value)
    }
}
