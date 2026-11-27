package com.smartstudent.ai.ui.documents.ask

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import com.smartstudent.ai.data.AppException
import com.smartstudent.ai.data.repository.AcademicAssistantRepository
import com.smartstudent.ai.data.repository.DocumentRepository
import com.smartstudent.ai.di.appContainer
import com.smartstudent.ai.domain.model.AcademicAnswer
import com.smartstudent.ai.domain.model.AcademicQuestionLimits
import com.smartstudent.ai.domain.model.Document
import com.smartstudent.ai.domain.model.DocumentStatus
import com.smartstudent.ai.ui.common.UiState
import com.smartstudent.ai.ui.common.UserMessage
import com.smartstudent.ai.ui.common.toListUiState
import com.smartstudent.ai.ui.common.toUserMessage
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

/** One question and the assistant's answer. [sourceNames] are the documents the student limited it to (empty = all). */
data class AskExchange(
    val localId: Long,
    val question: String,
    val answer: AcademicAnswer,
    val sourceNames: List<String> = emptyList(),
)

data class AskDocumentsUiState(
    val question: String = "",
    /** Oldest first. Kept only while the screen lives: `assistant/ask` stores nothing. */
    val exchanges: List<AskExchange> = emptyList(),
    /** The question waiting for an answer. */
    val asking: String? = null,
    /** The student's ready documents, which the question can use. */
    val readyDocuments: UiState<List<Document>> = UiState.Loading,
    /** The documents the student chose; null means all ready documents. Never empty. */
    val selectedIds: Set<String>? = null,
    val isPickingSources: Boolean = false,
    /** Why the last question got no answer, shown once as a snackbar. */
    val error: UserMessage? = null,
) {
    val questionLength: Int get() = question.trim().length
    val questionTooLong: Boolean get() = questionLength > AcademicQuestionLimits.QUESTION_MAX

    /** With no ready documents the backend can only say "not enough information", so asking waits for one. */
    val hasNoReadyDocuments: Boolean get() = readyDocuments is UiState.Empty

    val canAsk: Boolean get() = asking == null && questionLength > 0 && !questionTooLong && !hasNoReadyDocuments

    val selectedDocuments: List<Document>
        get() = selectedIds?.let { ids -> (readyDocuments as? UiState.Success)?.data.orEmpty().filter { it.id in ids } }.orEmpty()
}

/**
 * Questions about the student's documents (Sprint 4, `POST assistant/ask`). One question at a time. A question that
 * fails stays in the input so the student can send it again; "not enough information" is an answer, not an error.
 */
class AskDocumentsViewModel(
    private val assistant: AcademicAssistantRepository,
    private val documents: DocumentRepository,
) : ViewModel() {

    private val _uiState = MutableStateFlow(AskDocumentsUiState())
    val uiState: StateFlow<AskDocumentsUiState> = _uiState.asStateFlow()

    private var documentsJob: Job? = null
    private var nextLocalId = 0L

    init {
        loadDocuments()
    }

    /** Loads the ready documents again, e.g. after one finished processing while the screen was away. */
    fun loadDocuments() {
        documentsJob?.cancel()
        documentsJob = viewModelScope.launch {
            val next = try {
                repositoryReadyDocuments().toListUiState()
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                UiState.Error(e.toUserMessage())
            }
            _uiState.update { state ->
                val ready = (next as? UiState.Success)?.data.orEmpty().map { it.id }.toSet()
                // A chosen document that's gone or no longer ready drops out of the choice; none left means all.
                val selected = state.selectedIds?.intersect(ready)?.takeIf { it.isNotEmpty() }
                state.copy(readyDocuments = next, selectedIds = if (next is UiState.Error) state.selectedIds else selected)
            }
        }
    }

    private suspend fun repositoryReadyDocuments() = documents.getDocuments().filter { it.status == DocumentStatus.READY }

    fun onQuestionChange(text: String) {
        if (_uiState.value.asking != null) return
        // A hard cap far above the limit keeps a huge paste from filling the state; the counter shows the limit.
        _uiState.update { it.copy(question = text.take(AcademicQuestionLimits.QUESTION_MAX * 2)) }
    }

    fun openSourcePicker() {
        if (_uiState.value.readyDocuments is UiState.Success) _uiState.update { it.copy(isPickingSources = true) }
    }

    fun closeSourcePicker() = _uiState.update { it.copy(isPickingSources = false) }

    /** [ids] empty or all ready documents means "all". */
    fun chooseSources(ids: Set<String>) = _uiState.update { state ->
        val ready = (state.readyDocuments as? UiState.Success)?.data.orEmpty().map { it.id }.toSet()
        val chosen = ids.intersect(ready)
        state.copy(selectedIds = chosen.takeIf { it.isNotEmpty() && it != ready }, isPickingSources = false)
    }

    fun ask() {
        val state = _uiState.value
        if (!state.canAsk) return
        val question = state.question.trim()
        val selectedIds = state.selectedIds
        val sourceNames = state.selectedDocuments.map { it.filename }
        _uiState.update { it.copy(asking = question, error = null) }
        viewModelScope.launch {
            try {
                val answer = assistant.ask(question, selectedIds?.toList())
                _uiState.update {
                    it.copy(
                        asking = null,
                        question = "",
                        exchanges = it.exchanges + AskExchange(nextLocalId++, question, answer, sourceNames),
                    )
                }
            } catch (e: CancellationException) {
                _uiState.update { it.copy(asking = null) }
                throw e
            } catch (e: Exception) {
                val chosenGone = selectedIds != null && (e is AppException.NotFound || e is AppException.Conflict)
                _uiState.update {
                    it.copy(
                        asking = null,
                        error = when {
                            // A chosen document was deleted or isn't ready any more: ask again with all of them.
                            chosenGone -> UserMessage.ChosenDocumentsUnavailable
                            // Without a choice, 404 can only mean the assistant endpoint is missing.
                            e is AppException.NotFound -> UserMessage.ServiceUnavailable
                            else -> e.toUserMessage()
                        },
                        selectedIds = if (chosenGone) null else it.selectedIds,
                    )
                }
                if (chosenGone) loadDocuments()
            }
        }
    }

    fun errorShown() = _uiState.update { it.copy(error = null) }

    companion object {
        val Factory = viewModelFactory {
            initializer {
                val container = appContainer()
                AskDocumentsViewModel(container.academicAssistantRepository, container.documentRepository)
            }
        }
    }
}
