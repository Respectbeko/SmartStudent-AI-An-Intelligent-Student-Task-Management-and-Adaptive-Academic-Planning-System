package com.smartstudent.ai.ui.documents.ask

import com.smartstudent.ai.data.AppException
import com.smartstudent.ai.domain.model.AcademicAnswer
import com.smartstudent.ai.domain.model.AcademicQuestionLimits
import com.smartstudent.ai.domain.model.Citation
import com.smartstudent.ai.domain.model.Document
import com.smartstudent.ai.domain.model.DocumentKind
import com.smartstudent.ai.domain.model.DocumentStatus
import com.smartstudent.ai.testing.MainDispatcherRule
import com.smartstudent.ai.testing.StubAcademicAssistantRepository
import com.smartstudent.ai.testing.StubDocumentRepository
import com.smartstudent.ai.ui.common.UiState
import com.smartstudent.ai.ui.common.UserMessage
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import java.time.LocalDateTime

class AskDocumentsViewModelTest {

    @get:Rule
    val mainDispatcherRule = MainDispatcherRule()

    private fun document(id: String, status: DocumentStatus = DocumentStatus.READY) =
        Document(id, "$id.pdf", DocumentKind.PDF, status, uploadedAt = LocalDateTime.of(2026, 11, 27, 12, 0))

    private val answered = AcademicAnswer.Answered("Paging splits memory into frames.", listOf(Citation("d1", "d1.pdf", page = 4, excerpt = "Frames…")))

    private fun viewModel(
        ask: suspend (String, List<String>?) -> AcademicAnswer = { _, _ -> answered },
        documents: suspend () -> List<Document> = { listOf(document("d1"), document("d2"), document("d3", DocumentStatus.PROCESSING)) },
    ) = AskDocumentsViewModel(StubAcademicAssistantRepository(ask), StubDocumentRepository(list = documents))

    @Test
    fun `only ready documents can be searched`() = runTest {
        val vm = viewModel()
        assertEquals(listOf("d1", "d2"), (vm.uiState.value.readyDocuments as UiState.Success).data.map { it.id })
    }

    @Test
    fun `with no ready documents asking waits`() = runTest {
        val vm = viewModel(documents = { listOf(document("d3", DocumentStatus.PROCESSING)) })
        vm.onQuestionChange("What is paging?")
        assertTrue(vm.uiState.value.hasNoReadyDocuments)
        assertFalse(vm.uiState.value.canAsk)
    }

    @Test
    fun `a documents load failure still lets the student ask`() = runTest {
        val vm = viewModel(documents = { throw AppException.Network() })
        vm.onQuestionChange("What is paging?")
        assertEquals(UiState.Error(UserMessage.Network), vm.uiState.value.readyDocuments)
        assertTrue(vm.uiState.value.canAsk)
    }

    @Test
    fun `asking sends the trimmed question to all documents and keeps the answer`() = runTest {
        val asked = mutableListOf<Pair<String, List<String>?>>()
        val vm = viewModel(ask = { q, ids -> asked += q to ids; answered })

        vm.onQuestionChange("   ")
        assertFalse(vm.uiState.value.canAsk)
        vm.onQuestionChange("  What is paging?  ")
        vm.ask()

        assertEquals(listOf("What is paging?" to null), asked)
        val exchange = vm.uiState.value.exchanges.single()
        assertEquals("What is paging?", exchange.question)
        assertEquals(answered, exchange.answer)
        assertTrue(exchange.sourceNames.isEmpty())
        assertEquals("", vm.uiState.value.question)
        assertNull(vm.uiState.value.asking)
    }

    @Test
    fun `insufficient evidence is an answer, not an error`() = runTest {
        val vm = viewModel(ask = { _, _ -> AcademicAnswer.InsufficientEvidence })
        vm.onQuestionChange("When is the exam?")
        vm.ask()
        assertEquals(AcademicAnswer.InsufficientEvidence, vm.uiState.value.exchanges.single().answer)
        assertNull(vm.uiState.value.error)
    }

    @Test
    fun `one question at a time, and the input is locked meanwhile`() = runTest {
        val gate = CompletableDeferred<AcademicAnswer>()
        var calls = 0
        val vm = viewModel(ask = { _, _ -> calls++; gate.await() })
        vm.onQuestionChange("First")
        vm.ask()
        assertEquals("First", vm.uiState.value.asking)
        vm.onQuestionChange("Second")
        vm.ask()
        assertEquals(1, calls)
        assertEquals("First", vm.uiState.value.question)

        gate.complete(answered)
        assertNull(vm.uiState.value.asking)
    }

    @Test
    fun `a failed question stays in the input with the reason`() = runTest {
        var fail = true
        val vm = viewModel(ask = { _, _ -> if (fail) throw AppException.ServiceUnavailable() else answered })
        vm.onQuestionChange("What is paging?")
        vm.ask()
        assertEquals(UserMessage.ServiceUnavailable, vm.uiState.value.error)
        assertEquals("What is paging?", vm.uiState.value.question)
        assertTrue(vm.uiState.value.exchanges.isEmpty())

        vm.errorShown()
        fail = false
        vm.ask()
        assertNull(vm.uiState.value.error)
        assertEquals(1, vm.uiState.value.exchanges.size)
    }

    @Test
    fun `a 404 without chosen documents means the assistant isn't there`() = runTest {
        val vm = viewModel(ask = { _, _ -> throw AppException.NotFound() })
        vm.onQuestionChange("Q")
        vm.ask()
        assertEquals(UserMessage.ServiceUnavailable, vm.uiState.value.error)
    }

    @Test
    fun `too long questions can't be sent`() = runTest {
        val vm = viewModel()
        vm.onQuestionChange("a".repeat(AcademicQuestionLimits.QUESTION_MAX))
        assertTrue(vm.uiState.value.canAsk)
        vm.onQuestionChange("a".repeat(AcademicQuestionLimits.QUESTION_MAX + 1))
        assertTrue(vm.uiState.value.questionTooLong)
        assertFalse(vm.uiState.value.canAsk)
    }

    @Test
    fun `chosen documents restrict the question and are named on the answer`() = runTest {
        val asked = mutableListOf<List<String>?>()
        val vm = viewModel(ask = { _, ids -> asked += ids; answered })

        vm.openSourcePicker()
        assertTrue(vm.uiState.value.isPickingSources)
        vm.chooseSources(setOf("d2", "d3")) // d3 isn't ready, so it can't be chosen
        assertEquals(setOf("d2"), vm.uiState.value.selectedIds)
        assertFalse(vm.uiState.value.isPickingSources)

        vm.onQuestionChange("Q")
        vm.ask()
        assertEquals(listOf(listOf("d2")), asked)
        assertEquals(listOf("d2.pdf"), vm.uiState.value.exchanges.single().sourceNames)
    }

    @Test
    fun `choosing none or every document means all`() = runTest {
        val vm = viewModel()
        vm.chooseSources(setOf("d1"))
        vm.chooseSources(emptySet())
        assertNull(vm.uiState.value.selectedIds)
        vm.chooseSources(setOf("d1", "d2"))
        assertNull(vm.uiState.value.selectedIds)
    }

    @Test
    fun `a chosen document that's gone resets the choice to all and reloads`() = runTest {
        var loads = 0
        val vm = viewModel(
            ask = { _, _ -> throw AppException.Conflict("Document not ready") },
            documents = { loads++; listOf(document("d1"), document("d2")) },
        )
        vm.chooseSources(setOf("d1"))
        vm.onQuestionChange("Q")
        vm.ask()

        assertEquals(UserMessage.ChosenDocumentsUnavailable, vm.uiState.value.error)
        assertNull(vm.uiState.value.selectedIds)
        assertEquals("Q", vm.uiState.value.question)
        assertEquals(2, loads)
    }

    @Test
    fun `reloading drops chosen documents that are no longer ready`() = runTest {
        var ready = listOf(document("d1"), document("d2"))
        val vm = viewModel(documents = { ready })
        vm.chooseSources(setOf("d1"))

        ready = listOf(document("d2"))
        vm.loadDocuments()
        assertNull(vm.uiState.value.selectedIds)
    }
}
