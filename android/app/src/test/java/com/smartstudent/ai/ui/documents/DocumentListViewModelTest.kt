package com.smartstudent.ai.ui.documents

import com.smartstudent.ai.data.AppException
import com.smartstudent.ai.data.files.PickedFileReader
import com.smartstudent.ai.domain.model.Document
import com.smartstudent.ai.domain.model.DocumentKind
import com.smartstudent.ai.domain.model.DocumentLimits
import com.smartstudent.ai.domain.model.DocumentMimeTypes
import com.smartstudent.ai.domain.model.DocumentStatus
import com.smartstudent.ai.domain.model.DocumentUpload
import com.smartstudent.ai.testing.MainDispatcherRule
import com.smartstudent.ai.testing.StubDocumentRepository
import com.smartstudent.ai.ui.common.UiState
import com.smartstudent.ai.ui.common.UserMessage
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import java.io.ByteArrayInputStream
import java.time.LocalDateTime

@OptIn(ExperimentalCoroutinesApi::class)
class DocumentListViewModelTest {

    @get:Rule
    val mainDispatcherRule = MainDispatcherRule()

    private val now = LocalDateTime.of(2026, 11, 27, 12, 0)

    private fun document(id: String, status: DocumentStatus = DocumentStatus.READY) =
        Document(id, "$id.pdf", DocumentKind.PDF, status, uploadedAt = now)

    private fun file(name: String = "notes.pdf", mimeType: String? = DocumentMimeTypes.PDF, size: Long = 1000) =
        DocumentUpload(name, mimeType, size) { ByteArrayInputStream(ByteArray(0)) }

    private fun viewModel(repository: StubDocumentRepository, reader: PickedFileReader = PickedFileReader { file() }) =
        DocumentListViewModel(repository, reader, pollIntervalMillis = 2_000)

    private val DocumentListViewModel.documents get() = (uiState.value.documents as UiState.Success).data

    /**
     * Runs [block] while polling and always stops it: a polling loop left running keeps the test scheduler busy, so a
     * failed assertion would hang the test run instead of failing it.
     */
    private inline fun DocumentListViewModel.whilePolling(block: () -> Unit) {
        startPolling()
        try {
            block()
        } finally {
            stopPolling()
        }
    }

    @Test
    fun `loads the list, or empty, or an error that retry clears`() = runTest {
        var result: () -> List<Document> = { throw AppException.Network() }
        val vm = viewModel(StubDocumentRepository(list = { result() }))
        assertEquals(UiState.Error(UserMessage.Network), vm.uiState.value.documents)

        result = { emptyList() }
        vm.retry()
        assertEquals(UiState.Empty, vm.uiState.value.documents)
        assertFalse(vm.uiState.value.canAsk)

        result = { listOf(document("d1")) }
        vm.retry()
        assertEquals(listOf("d1"), vm.documents.map { it.id })
        assertTrue(vm.uiState.value.canAsk)
    }

    @Test
    fun `asking needs a ready document`() = runTest {
        val vm = viewModel(StubDocumentRepository(list = { listOf(document("d1", DocumentStatus.PROCESSING), document("d2", DocumentStatus.FAILED)) }))
        assertFalse(vm.uiState.value.canAsk)
    }

    @Test
    fun `polling updates processing documents until they are ready, only while visible`() = runTest {
        var polls = 0
        val vm = viewModel(
            StubDocumentRepository(
                list = { listOf(document("d1", DocumentStatus.PROCESSING), document("d2")) },
                get = { id ->
                    assertEquals("only processing documents are polled", "d1", id)
                    polls++
                    document(id, if (polls >= 2) DocumentStatus.READY else DocumentStatus.PROCESSING)
                },
            ),
        )
        advanceTimeBy(10_000)
        assertEquals("no polling before the screen is visible", 0, polls)

        vm.whilePolling {
            advanceTimeBy(2_001)
            assertEquals(1, polls)
            assertEquals(DocumentStatus.PROCESSING, vm.documents[0].status)
            advanceTimeBy(2_000)
            assertEquals(DocumentStatus.READY, vm.documents[0].status)
            advanceTimeBy(10_000)
            assertEquals("a ready document isn't polled again", 2, polls)
        }
    }

    @Test
    fun `stopping polling stops the requests`() = runTest {
        var polls = 0
        val vm = viewModel(StubDocumentRepository(list = { listOf(document("d1", DocumentStatus.PROCESSING)) }, get = { polls++; document(it, DocumentStatus.PROCESSING) }))
        vm.whilePolling {
            vm.startPolling() // a second start doesn't double the polls
            advanceTimeBy(2_001)
            assertEquals(1, polls)
        }
        advanceTimeBy(20_000)
        assertEquals(1, polls)
    }

    @Test
    fun `a failed poll is skipped and a deleted document leaves the list`() = runTest {
        var answer: (String) -> Document = { throw AppException.Network() }
        val vm = viewModel(StubDocumentRepository(list = { listOf(document("d1", DocumentStatus.PROCESSING)) }, get = { answer(it) }))
        vm.whilePolling {
            advanceTimeBy(2_001)
            assertEquals(DocumentStatus.PROCESSING, vm.documents.single().status)
            assertNull("poll failures aren't shown", vm.uiState.value.message)

            answer = { throw AppException.NotFound() }
            advanceTimeBy(2_000)
            assertEquals(UiState.Empty, vm.uiState.value.documents)
        }
    }

    @Test
    fun `a successful upload goes to the top of the list`() = runTest {
        var sent: DocumentUpload? = null
        val vm = viewModel(
            StubDocumentRepository(
                list = { listOf(document("d1")) },
                upload = { sent = it; document("d2", DocumentStatus.PROCESSING) },
            ),
        )

        vm.onFilePicked("content://picked/1")

        assertEquals("notes.pdf", sent?.filename)
        assertEquals(listOf("d2", "d1"), vm.documents.map { it.id })
        assertEquals(UserMessage.DocumentUploaded, vm.uiState.value.message)
        assertFalse(vm.uiState.value.isUploading)
        vm.messageShown()
        assertNull(vm.uiState.value.message)
    }

    @Test
    fun `an upload into an empty list makes it a list`() = runTest {
        val vm = viewModel(StubDocumentRepository(upload = { document("d1", DocumentStatus.PROCESSING) }))
        vm.onFilePicked("content://picked/1")
        assertEquals(listOf("d1"), vm.documents.map { it.id })
    }

    @Test
    fun `an upload after a failed load loads the list again so the document shows`() = runTest {
        var stored = emptyList<Document>()
        var fail = true
        val vm = viewModel(
            StubDocumentRepository(
                list = { if (fail) throw AppException.Network() else stored },
                upload = { document("d1", DocumentStatus.PROCESSING).also { stored = listOf(it) } },
            ),
        )
        assertTrue(vm.uiState.value.documents is UiState.Error)

        fail = false
        vm.onFilePicked("content://picked/1")

        assertEquals(listOf("d1"), vm.documents.map { it.id })
    }

    @Test
    fun `a late processing answer doesn't undo a refresh that saw the document ready`() = runTest {
        val pollAnswer = CompletableDeferred<Document>()
        var listed = listOf(document("d1", DocumentStatus.PROCESSING))
        val vm = viewModel(StubDocumentRepository(list = { listed }, get = { pollAnswer.await() }))
        vm.whilePolling {
            advanceTimeBy(2_001) // the poll is now waiting for its answer

            listed = listOf(document("d1", DocumentStatus.READY))
            vm.refresh()
            pollAnswer.complete(document("d1", DocumentStatus.PROCESSING))

            assertEquals(DocumentStatus.READY, vm.documents.single().status)
        }
    }

    @Test
    fun `only one upload runs at a time and the uploading name shows`() = runTest {
        val gate = CompletableDeferred<Document>()
        var uploads = 0
        val vm = viewModel(StubDocumentRepository(upload = { uploads++; gate.await() }))

        vm.onFilePicked("content://picked/1")
        assertEquals("notes.pdf", vm.uiState.value.uploadingName)
        vm.onFilePicked("content://picked/2")
        assertEquals(1, uploads)

        gate.complete(document("d1", DocumentStatus.PROCESSING))
        assertNull(vm.uiState.value.uploadingName)
    }

    @Test
    fun `files are checked before anything is sent`() = runTest {
        val cases = listOf(
            null to UserMessage.FileUnreadable,
            file(mimeType = null) to UserMessage.FileTypeUnsupported,
            file(size = 0) to UserMessage.FileEmpty,
            file(size = DocumentLimits.MAX_FILE_BYTES + 1) to UserMessage.FileTooLarge,
        )
        for ((picked, expected) in cases) {
            // The stub's upload isn't set, so sending anything fails the test.
            val vm = viewModel(StubDocumentRepository(), reader = { picked })
            vm.onFilePicked("content://picked/1")
            assertEquals(expected, vm.uiState.value.message)
            assertFalse(vm.uiState.value.isUploading)
        }
    }

    @Test
    fun `the 50 document limit is checked before uploading`() = runTest {
        val vm = viewModel(StubDocumentRepository(list = { (1..DocumentLimits.MAX_DOCUMENTS).map { document("d$it") } }))
        vm.onFilePicked("content://picked/1")
        assertEquals(UserMessage.DocumentLimitReached, vm.uiState.value.message)
    }

    @Test
    fun `backend upload refusals are explained`() = runTest {
        val cases = listOf(
            AppException.Server(code = 413) to UserMessage.FileTooLarge,
            AppException.Server(code = 415) to UserMessage.FileTypeUnsupported,
            AppException.Server("  ", code = 415) to UserMessage.FileTypeUnsupported,
            // The backend's 415s differ (backend/app/uploads.py), so its detail is shown as it is.
            AppException.Server(TYPE_MISMATCH, code = 415) to UserMessage.Text(TYPE_MISMATCH),
            AppException.Server(UNPACKS_TOO_LARGE, code = 415) to UserMessage.Text(UNPACKS_TOO_LARGE),
            AppException.Server(TOO_LARGE, code = 413) to UserMessage.Text(TOO_LARGE),
            AppException.Conflict("You have 50 documents.") to UserMessage.Text("You have 50 documents."),
            AppException.Conflict() to UserMessage.DocumentLimitReached,
            AppException.Network() to UserMessage.Network,
        )
        for ((error, expected) in cases) {
            val vm = viewModel(StubDocumentRepository(upload = { throw error }))
            vm.onFilePicked("content://picked/1")
            assertEquals(expected, vm.uiState.value.message)
            assertEquals(UiState.Empty, vm.uiState.value.documents)
        }
    }

    @Test
    fun `delete asks first, then removes the document`() = runTest {
        val deleted = mutableListOf<String>()
        val vm = viewModel(StubDocumentRepository(list = { listOf(document("d1"), document("d2")) }, delete = { deleted += it }))

        vm.requestDelete(vm.documents[0])
        assertEquals("d1", vm.uiState.value.pendingDelete?.id)
        vm.cancelDelete()
        assertNull(vm.uiState.value.pendingDelete)
        assertTrue(deleted.isEmpty())

        vm.requestDelete(vm.documents[0])
        vm.confirmDelete()
        assertEquals(listOf("d1"), deleted)
        assertEquals(listOf("d2"), vm.documents.map { it.id })
        assertTrue(vm.uiState.value.deletingIds.isEmpty())
    }

    @Test
    fun `a failed delete keeps the document and says why`() = runTest {
        val vm = viewModel(StubDocumentRepository(list = { listOf(document("d1")) }, delete = { throw AppException.Network() }))
        vm.requestDelete(vm.documents[0])
        vm.confirmDelete()
        assertEquals(listOf("d1"), vm.documents.map { it.id })
        assertEquals(UserMessage.Network, vm.uiState.value.message)
        assertTrue(vm.uiState.value.deletingIds.isEmpty())
    }

    @Test
    fun `a failed refresh keeps the list`() = runTest {
        var fail = false
        val vm = viewModel(StubDocumentRepository(list = { if (fail) throw AppException.Network() else listOf(document("d1")) }))
        fail = true
        vm.refresh()
        assertEquals(listOf("d1"), vm.documents.map { it.id })
        assertEquals(UserMessage.Network, vm.uiState.value.message)
        assertFalse(vm.uiState.value.isRefreshing)
    }
}

// The backend's upload refusal texts (backend/app/uploads.py).
private const val TYPE_MISMATCH = "This file's content doesn't match its type, so it can't be uploaded."
private const val UNPACKS_TOO_LARGE = "This file is too large once unpacked, so it can't be read."
private const val TOO_LARGE = "This file is larger than 10 MB. Choose a smaller file."
