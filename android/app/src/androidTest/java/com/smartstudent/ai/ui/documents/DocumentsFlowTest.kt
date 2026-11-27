package com.smartstudent.ai.ui.documents

import androidx.activity.ComponentActivity
import androidx.compose.ui.test.ExperimentalTestApi
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsEnabled
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.hasAnyAncestor
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isDialog
import androidx.compose.ui.test.junit4.v2.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTextInput
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.smartstudent.ai.R
import com.smartstudent.ai.data.files.PickedFileReader
import com.smartstudent.ai.data.repository.AcademicAssistantRepository
import com.smartstudent.ai.data.repository.DocumentRepository
import com.smartstudent.ai.data.repository.FakeDocumentRepository
import com.smartstudent.ai.domain.model.AcademicAnswer
import com.smartstudent.ai.domain.model.Citation
import com.smartstudent.ai.domain.model.Document
import com.smartstudent.ai.domain.model.DocumentLimits
import com.smartstudent.ai.domain.model.DocumentMimeTypes
import com.smartstudent.ai.domain.model.DocumentStatus
import com.smartstudent.ai.domain.model.DocumentUpload
import com.smartstudent.ai.ui.documents.ask.AskDocumentsRoute
import com.smartstudent.ai.ui.documents.ask.AskDocumentsViewModel
import com.smartstudent.ai.ui.theme.SmartStudentTheme
import kotlinx.coroutines.runBlocking
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import java.io.ByteArrayInputStream

/**
 * The Sprint 4 document screens: upload, processing status, delete, and questions with sources. The system file
 * picker can't be driven from a test, so the list's upload button hands [nextFile] straight to the ViewModel.
 */
@OptIn(ExperimentalTestApi::class)
@RunWith(AndroidJUnit4::class)
class DocumentsFlowTest {

    @get:Rule
    val rule = createAndroidComposeRule<ComponentActivity>()

    /** Documents stay PROCESSING until a test sets [processed], so no step races the polling clock. */
    @Volatile private var processed = false
    private val fake = FakeDocumentRepository(latencyMillis = 0, pollsUntilReady = Int.MAX_VALUE)
    private val documents = object : DocumentRepository by fake {
        private fun Document.withProgress() = if (processed && status == DocumentStatus.PROCESSING) copy(status = DocumentStatus.READY) else this
        override suspend fun getDocuments() = fake.getDocuments().map { it.withProgress() }
        override suspend fun getDocument(id: String) = fake.getDocument(id).withProgress()
    }
    private var nextFile: DocumentUpload? = pdf("os-lecture-7.pdf")
    private val reader = PickedFileReader { nextFile }

    private fun pdf(name: String, size: Long = 2_000) =
        DocumentUpload(name, DocumentMimeTypes.PDF, size) { ByteArrayInputStream(ByteArray(0)) }

    private fun string(id: Int, vararg args: Any) = rule.activity.getString(id, *args)

    private fun showList() {
        val viewModel = DocumentListViewModel(documents, reader, pollIntervalMillis = 300)
        rule.setContent {
            SmartStudentTheme {
                DocumentListRoute(onAsk = {}, viewModel = viewModel, pickFile = { viewModel.onFilePicked("content://test/1") })
            }
        }
        rule.waitUntilAtLeastOneExists(hasText(string(R.string.documents_empty)), timeoutMillis = 5_000)
    }

    @Test
    fun uploadedDocumentIsProcessedThenReady() {
        showList()
        rule.onNodeWithText(string(R.string.documents_ask_action)).assertIsNotEnabled()

        rule.onNodeWithContentDescription(string(R.string.documents_upload)).performClick()

        rule.waitUntilAtLeastOneExists(hasText("os-lecture-7.pdf"), timeoutMillis = 5_000)
        rule.onNodeWithText(string(R.string.documents_status_processing)).assertIsDisplayed()
        rule.onNodeWithText(string(R.string.documents_ask_action)).assertIsNotEnabled()

        processed = true
        rule.waitUntilAtLeastOneExists(hasText(string(R.string.documents_status_ready)), timeoutMillis = 5_000)
        rule.onNodeWithText(string(R.string.documents_ask_action)).assertIsEnabled()
    }

    @Test
    fun tooLargeFileIsRefusedBeforeUploading() {
        nextFile = pdf("huge.pdf", size = DocumentLimits.MAX_FILE_BYTES + 1)
        showList()

        rule.onNodeWithContentDescription(string(R.string.documents_upload)).performClick()

        rule.waitUntilAtLeastOneExists(hasText(string(R.string.error_file_too_large, 10)), timeoutMillis = 5_000)
        rule.onNodeWithText("huge.pdf").assertDoesNotExist()
    }

    @Test
    fun deleteAsksFirstAndRemovesTheDocument() {
        showList()
        rule.onNodeWithContentDescription(string(R.string.documents_upload)).performClick()
        rule.waitUntilAtLeastOneExists(hasText("os-lecture-7.pdf"), timeoutMillis = 5_000)

        rule.onNodeWithContentDescription(string(R.string.documents_delete, "os-lecture-7.pdf")).performClick()
        rule.onNodeWithText(string(R.string.documents_delete_title)).assertIsDisplayed()
        rule.onNode(hasText(string(R.string.action_cancel)) and hasAnyAncestor(isDialog())).performClick()
        rule.onNodeWithText("os-lecture-7.pdf").assertIsDisplayed()

        rule.onNodeWithContentDescription(string(R.string.documents_delete, "os-lecture-7.pdf")).performClick()
        rule.onNode(hasText(string(R.string.action_delete)) and hasAnyAncestor(isDialog())).performClick()
        rule.waitUntilAtLeastOneExists(hasText(string(R.string.documents_empty)), timeoutMillis = 5_000)
        rule.onNodeWithText("os-lecture-7.pdf").assertDoesNotExist()
    }

    /** The ask screen with one ready document and an assistant that always gives [answer]. */
    private fun showAsk(answer: AcademicAnswer) {
        val assistant = object : AcademicAssistantRepository {
            override suspend fun ask(question: String, documentIds: List<String>?) = answer
        }
        runBlocking { documents.upload(pdf("os-lecture-7.pdf")) }
        processed = true
        val viewModel = AskDocumentsViewModel(assistant, documents)
        rule.setContent { SmartStudentTheme { AskDocumentsRoute(onBack = {}, viewModel = viewModel) } }
        rule.waitUntilAtLeastOneExists(hasText(string(R.string.ask_empty)), timeoutMillis = 5_000)
    }

    @Test
    fun answerShowsItsSources() {
        showAsk(
            AcademicAnswer.Answered(
                "Each process gets a fixed time quantum.",
                listOf(Citation("doc-1", "os-lecture-7.pdf", page = 12, excerpt = "Each process gets a small unit of CPU time")),
            ),
        )

        rule.onNode(hasSetTextAction()).performTextInput("How does round-robin work?")
        rule.onNodeWithContentDescription(string(R.string.ask_action)).performClick()

        rule.waitUntilAtLeastOneExists(hasText("Each process gets a fixed time quantum."), timeoutMillis = 5_000)
        rule.onNodeWithText("How does round-robin work?").assertIsDisplayed()
        rule.onNodeWithText(string(R.string.ask_sources)).assertIsDisplayed()
        rule.onNodeWithText(string(R.string.chat_citation_label, "os-lecture-7.pdf", string(R.string.chat_citation_page, 12))).assertIsDisplayed()
    }

    @Test
    fun insufficientEvidenceIsExplained() {
        showAsk(AcademicAnswer.InsufficientEvidence)

        rule.onNode(hasSetTextAction()).performTextInput("When is the final exam?")
        rule.onNodeWithContentDescription(string(R.string.ask_action)).performClick()

        rule.waitUntilAtLeastOneExists(hasText(string(R.string.ask_insufficient_title)), timeoutMillis = 5_000)
        rule.onNodeWithText(string(R.string.ask_insufficient_body)).assertIsDisplayed()
    }
}
