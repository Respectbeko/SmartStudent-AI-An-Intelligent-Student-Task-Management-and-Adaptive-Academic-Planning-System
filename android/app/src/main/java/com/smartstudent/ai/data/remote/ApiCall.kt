package com.smartstudent.ai.data.remote

import com.smartstudent.ai.data.AppException
import com.smartstudent.ai.data.remote.dto.parseApiErrorMessage
import kotlinx.coroutines.CancellationException
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import retrofit2.HttpException
import java.io.IOException

/**
 * Runs a Retrofit call and translates its failures into [AppException], so network repositories
 * never leak HTTP or Retrofit types to ViewModels.
 */
internal suspend fun <T> apiCall(json: Json = NetworkModule.json, block: suspend () -> T): T = try {
    block()
} catch (e: CancellationException) {
    throw e
} catch (e: HttpException) {
    throw e.toAppException(json)
} catch (e: IOException) {
    throw AppException.Network(e)
} catch (e: SerializationException) {
    // The response didn't match the contract.
    throw AppException.Server(cause = e)
}

internal fun HttpException.toAppException(json: Json): AppException {
    val detail = parseApiErrorMessage(json, response()?.errorBody()?.string())?.takeIf { it.isNotBlank() }
    return when (code()) {
        401 -> AppException.Unauthorized(detail)
        404 -> AppException.NotFound()
        409 -> AppException.Conflict(detail)
        410 -> AppException.Expired()
        503 -> AppException.ServiceUnavailable(detail)
        else -> AppException.Server(detail, code())
    }
}
