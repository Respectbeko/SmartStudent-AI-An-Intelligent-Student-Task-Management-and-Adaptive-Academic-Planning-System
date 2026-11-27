package com.smartstudent.ai.data.files

import android.content.ContentResolver
import android.content.Context
import android.provider.OpenableColumns
import androidx.core.net.toUri
import com.smartstudent.ai.domain.model.DocumentLimits
import com.smartstudent.ai.domain.model.DocumentUpload
import com.smartstudent.ai.domain.model.supportedMimeType
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.IOException
import java.io.InputStream

/**
 * Reads what the app needs to know about a file the student picked (a `content://` uri as a string), so
 * ViewModels never touch Android types. Returns null when the file can't be read.
 */
fun interface PickedFileReader {
    suspend fun read(uri: String): DocumentUpload?
}

/** Reads picked files through the [ContentResolver]; the system picker grants the app read access to them. */
class ContentResolverFileReader(
    context: Context,
    private val ioDispatcher: CoroutineDispatcher = Dispatchers.IO,
) : PickedFileReader {

    private val resolver: ContentResolver = context.applicationContext.contentResolver

    override suspend fun read(uri: String): DocumentUpload? = withContext(ioDispatcher) {
        try {
            val parsed = uri.toUri()
            var name: String? = null
            var size: Long? = null
            resolver.query(parsed, arrayOf(OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE), null, null, null)?.use { cursor ->
                if (cursor.moveToFirst()) {
                    val nameIndex = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                    val sizeIndex = cursor.getColumnIndex(OpenableColumns.SIZE)
                    if (nameIndex >= 0 && !cursor.isNull(nameIndex)) name = cursor.getString(nameIndex)
                    if (sizeIndex >= 0 && !cursor.isNull(sizeIndex)) size = cursor.getLong(sizeIndex)
                }
            }
            val open = { resolver.openInputStream(parsed) ?: throw IOException("No stream for the picked file") }
            // Some providers don't report a size; count the bytes then (stopping just past the limit).
            val bytes = size?.takeIf { it >= 0 } ?: open().use { it.countBytes(DocumentLimits.MAX_FILE_BYTES + 1) }
            val filename = name?.substringAfterLast('/')?.trim()?.takeIf { it.isNotEmpty() } ?: parsed.lastPathSegment ?: "document"
            DocumentUpload(
                filename = filename,
                mimeType = supportedMimeType(resolver.getType(parsed), filename),
                sizeBytes = bytes,
                open = open,
            )
        } catch (e: CancellationException) {
            throw e
        } catch (_: IOException) {
            null
        } catch (_: RuntimeException) {
            // SecurityException when the picker's read permission is gone (e.g. after the app restarted); file
            // providers also throw IllegalArgumentException, IllegalStateException or UnsupportedOperationException.
            null
        }
    }
}

private fun InputStream.countBytes(limit: Long): Long {
    val buffer = ByteArray(DEFAULT_BUFFER_SIZE)
    var total = 0L
    while (total < limit) {
        val read = read(buffer)
        if (read < 0) break
        total += read
    }
    return total
}
