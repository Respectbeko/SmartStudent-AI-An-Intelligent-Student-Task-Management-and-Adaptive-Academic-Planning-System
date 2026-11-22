package com.smartstudent.ai.data.remote

import kotlinx.serialization.json.Json
import okhttp3.Interceptor
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Response
import okhttp3.logging.HttpLoggingInterceptor
import retrofit2.Retrofit
import retrofit2.converter.kotlinx.serialization.asConverterFactory
import java.time.ZoneId
import java.util.concurrent.TimeUnit

object NetworkModule {

    /**
     * - ignoreUnknownKeys: the backend can add fields without breaking older app builds.
     * - coerceInputValues: an unknown enum value falls back to the property's default.
     * - explicitNulls = false: null fields are omitted, which gives PATCH bodies their "only send what changed" meaning.
     * - encodeDefaults: non-null defaults (e.g. priority = medium) are always sent.
     */
    val json: Json = Json {
        ignoreUnknownKeys = true
        coerceInputValues = true
        explicitNulls = false
        encodeDefaults = true
    }

    /**
     * Builds the Retrofit instance for the SmartStudent backend. [baseUrl] must end with `/`
     * (e.g. BuildConfig.API_BASE_URL). [tokenProvider] returns the signed-in user's access token, or null.
     * [zoneProvider] returns the phone's current time zone (read per request, so travel is picked up).
     * [onUnauthorized] gets the token of an authenticated request that came back `401`.
     */
    fun createRetrofit(
        baseUrl: String,
        tokenProvider: () -> String?,
        enableLogging: Boolean,
        zoneProvider: () -> ZoneId = ZoneId::systemDefault,
        onUnauthorized: (token: String) -> Unit = {},
    ): Retrofit {
        val client = OkHttpClient.Builder()
            .addInterceptor(AuthInterceptor(tokenProvider))
            // After AuthInterceptor, so it sees the token that was actually sent.
            .addInterceptor(UnauthorizedInterceptor(onUnauthorized))
            .addInterceptor(TimeZoneInterceptor(zoneProvider))
            .apply {
                if (enableLogging) {
                    addInterceptor(
                        HttpLoggingInterceptor().apply {
                            level = HttpLoggingInterceptor.Level.BODY
                            redactHeader("Authorization")
                        },
                    )
                }
            }
            .connectTimeout(15, TimeUnit.SECONDS)
            // Study plan generation and RAG answers run LLM agents on the backend and can be slow.
            .readTimeout(90, TimeUnit.SECONDS)
            .build()

        return Retrofit.Builder()
            .baseUrl(baseUrl)
            .client(client)
            .addConverterFactory(json.asConverterFactory("application/json".toMediaType()))
            .build()
    }
}

/**
 * Adds `Authorization: Bearer <token>` when the user is signed in. A request that already sets the
 * header (`users/me` during sign-in) keeps its own.
 */
class AuthInterceptor(private val tokenProvider: () -> String?) : Interceptor {
    override fun intercept(chain: Interceptor.Chain): Response {
        val token = tokenProvider()
        val request = if (token.isNullOrBlank() || chain.request().header(AUTHORIZATION) != null) {
            chain.request()
        } else {
            chain.request().newBuilder().header(AUTHORIZATION, "$BEARER$token").build()
        }
        return chain.proceed(request)
    }
}

/**
 * Reports `401` responses to authenticated requests: the token is invalid or expired, so the app signs
 * the student out. A `401` without a token (wrong password on sign-in) is left to the caller.
 */
class UnauthorizedInterceptor(private val onUnauthorized: (token: String) -> Unit) : Interceptor {
    override fun intercept(chain: Interceptor.Chain): Response {
        val response = chain.proceed(chain.request())
        if (response.code == 401) {
            val token = chain.request().header(AUTHORIZATION)?.removePrefix(BEARER)
            if (!token.isNullOrBlank()) onUnauthorized(token)
        }
        return response
    }
}

private const val AUTHORIZATION = "Authorization"
private const val BEARER = "Bearer "

/**
 * Contract v0.3 proposal: sends `X-Timezone: <IANA id>` (e.g. "Europe/Istanbul") on every request, so the
 * backend and AI can resolve relative dates ("due Friday") and date-only deadlines in the student's zone.
 */
class TimeZoneInterceptor(private val zoneProvider: () -> ZoneId) : Interceptor {
    override fun intercept(chain: Interceptor.Chain): Response =
        chain.proceed(chain.request().newBuilder().header(HEADER, zoneProvider().id).build())

    companion object {
        const val HEADER = "X-Timezone"
    }
}
