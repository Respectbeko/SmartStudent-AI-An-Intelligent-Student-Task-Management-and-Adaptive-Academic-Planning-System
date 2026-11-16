package com.smartstudent.ai.data.remote

import kotlinx.serialization.json.Json
import okhttp3.Interceptor
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Response
import okhttp3.logging.HttpLoggingInterceptor
import retrofit2.Retrofit
import retrofit2.converter.kotlinx.serialization.asConverterFactory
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
     */
    fun createRetrofit(
        baseUrl: String,
        tokenProvider: () -> String?,
        enableLogging: Boolean,
    ): Retrofit {
        val client = OkHttpClient.Builder()
            .addInterceptor(AuthInterceptor(tokenProvider))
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

/** Adds `Authorization: Bearer <token>` when the user is signed in. */
class AuthInterceptor(private val tokenProvider: () -> String?) : Interceptor {
    override fun intercept(chain: Interceptor.Chain): Response {
        val token = tokenProvider()
        val request = if (token.isNullOrBlank()) {
            chain.request()
        } else {
            chain.request().newBuilder().header("Authorization", "Bearer $token").build()
        }
        return chain.proceed(request)
    }
}
