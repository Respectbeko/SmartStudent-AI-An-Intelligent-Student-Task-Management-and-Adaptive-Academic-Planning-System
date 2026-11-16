package com.smartstudent.ai.data.remote.dto

import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive

/**
 * FastAPI's default error body. `detail` is a string for `HTTPException`, or a list of
 * `{loc, msg, type}` objects for 422 validation errors.
 */
@Serializable
data class ApiErrorBody(val detail: JsonElement? = null)

/**
 * Extracts a human-readable message from an error response body, or null if there isn't one.
 * For validation errors, the individual `msg` values are joined.
 */
fun parseApiErrorMessage(json: Json, body: String?): String? {
    if (body.isNullOrBlank()) return null
    val detail = runCatching { json.decodeFromString<ApiErrorBody>(body).detail }.getOrNull() ?: return null
    return when (detail) {
        is JsonPrimitive -> detail.contentOrNull
        is JsonArray -> detail
            .mapNotNull { item -> runCatching { item.jsonObject["msg"]?.jsonPrimitive?.contentOrNull }.getOrNull() }
            .joinToString("\n")
            .ifBlank { null }
        else -> null
    }
}
