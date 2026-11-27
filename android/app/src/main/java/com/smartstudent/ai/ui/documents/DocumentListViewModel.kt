package com.smartstudent.ai.ui.documents

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import com.smartstudent.ai.data.AppException
import com.smartstudent.ai.data.files.PickedFileReader
import com.smartstudent.ai.data.repository.DocumentRepository
import com.smartstudent.ai.di.appContainer
import com.smartstudent.ai.domain.model.Document
import com.smartstudent.ai.domain.model.DocumentLimits
import com.smartstudent.ai.domain.model.DocumentStatus
import com.smartstudent.ai.domain.model.UploadProblem
import com.smartstudent.ai.domain.model.uploadProblem
import com.smartstudent.ai.ui.common.UiState
import com.smartstudent.ai.ui.common.UserMessage
import com.smartstudent.ai.ui.common.toListUiState
import com.smartstudent.ai.ui.common.toUserMessage
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class DocumentListUiState(
    val documents: UiState<List<Document>> = UiState.Loading,
    /** Name of the file being uploaded; one upload at a time. */
    val uploadingName: String? = null,
    val isRefreshing: Boolean = false,
    /** The document waiting for the student to confirm its deletion. */
    val pendingDelete: Document? = null,
    val deletingIds: Set<String> = emptySet(),
    /** An action's outcome (upload, delete, refresh), shown once as a snackbar. */
    val message: UserMessage? = null,
) {
    val loadedDocuments: List<Document> get() = (documents as? UiState.Success)?.data.orEmpty()
    val canAsk: Boolean get() = loadedDocuments.any { it.status == DocumentStatus.READY }
    val isUploading: Boolean get() = uploadingName != null
}

/**
 * The student's documents: list, upload, processing status and delete (Sprint 4). While the screen is visible
 * ([startPolling]/[stopPolling]) it polls every PROCESSING document every [pollIntervalMillis] until it's READY or
 * FAILED, as the contract says. Failed polls are skipped quietly; the next one tries again.
 */
class DocumentListViewModel(
    private val repository: DocumentRepository,
    private val fileReader: PickedFileReader,
    private val pollIntervalMillis: Long = 2_000,
) : ViewModel() {

    private val _uiState = MutableStateFlow(DocumentListUiState())
    val uiState: StateFlow<DocumentListUiState> = _uiState.asStateFlow()

    private var loadJob: Job? = null
    private var pollJob: Job? = null

    init {
        load()
    }

    fun retry() = load()

    private fun load() {
        loadJob?.cancel()
        _uiState.update { it.copy(documents = UiState.Loading) }
        loadJob = viewModelScope.launch {
            val next = try {
                repository.getDocuments().toListUiState()
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                UiState.Error(e.toUserMessage())
            }
            _uiState.update { it.copy(documents = next) }
        }
    }

    /** Pull-to-refresh: keeps the shown list if it fails. */
    fun refresh() {
        val state = _uiState.value
        if (state.isRefreshing) return
        if (state.documents !is UiState.Success && state.documents !is UiState.Empty) return load()
        loadJob?.cancel()
        _uiState.update { it.copy(isRefreshing = true) }
        loadJob = viewModelScope.launch {
            try {
                val documents = repository.getDocuments()
                _uiState.update { it.copy(documents = documents.toListUiState(), isRefreshing = false) }
            } catch (e: CancellationException) {
                _uiState.update { it.copy(isRefreshing = false) }
                throw e
            } catch (e: Exception) {
                _uiState.update { it.copy(isRefreshing = false, message = e.toUserMessage()) }
            }
        }
    }

    fun startPolling() {
        if (pollJob?.isActive == true) return
        pollJob = viewModelScope.launch {
            while (true) {
                delay(pollIntervalMillis)
                val processing = _uiState.value.loadedDocuments.filter { it.status == DocumentStatus.PROCESSING }
                for (document in processing) pollOnce(document.id)
            }
        }
    }

    fun stopPolling() {
        pollJob?.cancel()
        pollJob = null
    }

    private suspend fun pollOnce(id: String) {
        try {
            val fresh = repository.getDocument(id)
            replaceDocument(fresh)
        } catch (e: CancellationException) {
            throw e
        } catch (_: AppException.NotFound) {
            // Deleted elsewhere.
            removeDocument(id)
        } catch (_: Exception) {
            // A network hiccup: the next poll tries again, and the list still shows "processing".
        }
    }

    /** The student picked a file in the system picker; [uri] is its `content://` uri. */
    fun onFilePicked(uri: String) {
        if (_uiState.value.isUploading) return
        // Marks the upload as started at once, so a second pick can't start another one while the file is read.
        _uiState.update { it.copy(uploadingName = "") }
        viewModelScope.launch {
            try {
                upload(uri)
            } finally {
                _uiState.update { it.copy(uploadingName = null) }
            }
        }
    }

    private suspend fun upload(uri: String) {
        val file = fileReader.read(uri) ?: return showMessage(UserMessage.FileUnreadable)
        when (file.uploadProblem()) {
            UploadProblem.UNSUPPORTED_TYPE -> return showMessage(UserMessage.FileTypeUnsupported)
            UploadProblem.EMPTY -> return showMessage(UserMessage.FileEmpty)
            UploadProblem.TOO_LARGE -> return showMessage(UserMessage.FileTooLarge)
            null -> Unit
        }
        if (_uiState.value.loadedDocuments.size >= DocumentLimits.MAX_DOCUMENTS) return showMessage(UserMessage.DocumentLimitReached)

        _uiState.update { it.copy(uploadingName = file.filename) }
        try {
            val document = repository.upload(file)
            addDocument(document)
            showMessage(UserMessage.DocumentUploaded)
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            showMessage(e.toUploadMessage())
        }
    }

    fun requestDelete(document: Document) {
        if (document.id in _uiState.value.deletingIds) return
        _uiState.update { it.copy(pendingDelete = document) }
    }

    fun cancelDelete() = _uiState.update { it.copy(pendingDelete = null) }

    fun confirmDelete() {
        val document = _uiState.value.pendingDelete ?: return
        _uiState.update { it.copy(pendingDelete = null, deletingIds = it.deletingIds + document.id) }
        viewModelScope.launch {
            try {
                repository.deleteDocument(document.id)
                removeDocument(document.id)
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                showMessage(e.toUserMessage())
            } finally {
                _uiState.update { it.copy(deletingIds = it.deletingIds - document.id) }
            }
        }
    }

    fun messageShown() = _uiState.update { it.copy(message = null) }

    private fun showMessage(message: UserMessage) = _uiState.update { it.copy(message = message) }

    private fun addDocument(document: Document) {
        var listKnown = true
        _uiState.update { state ->
            when (val documents = state.documents) {
                is UiState.Success -> state.copy(documents = UiState.Success(listOf(document) + documents.data.filterNot { it.id == document.id }))
                UiState.Empty -> state.copy(documents = UiState.Success(listOf(document)))
                UiState.Loading, is UiState.Error -> state.also { listKnown = false }
            }
        }
        // Still loading (that load may have been answered before the upload) or the load failed: load again, so the
        // new document shows.
        if (!listKnown) load()
    }

    private fun replaceDocument(document: Document) = _uiState.update { state ->
        val documents = state.documents as? UiState.Success ?: return@update state
        state.copy(
            documents = UiState.Success(
                documents.data.map { current ->
                    // Processing only ever ends, so a late "processing" answer can't undo a refresh that saw it finish.
                    val stale = current.status != DocumentStatus.PROCESSING && document.status == DocumentStatus.PROCESSING
                    if (current.id == document.id && !stale) document else current
                },
            ),
        )
    }

    private fun removeDocument(id: String) = _uiState.update { state ->
        val documents = state.documents as? UiState.Success ?: return@update state
        state.copy(documents = documents.data.filterNot { it.id == id }.toListUiState())
    }

    companion object {
        val Factory = viewModelFactory {
            initializer {
                val container = appContainer()
                DocumentListViewModel(container.documentRepository, container.pickedFileReader)
            }
        }
    }
}

/**
 * Upload refusals from the backend (contract: `413`, `415`, `409` at 50 documents) in the student's words. The
 * backend's own `detail` wins: one `415` means "not a supported type", another "the content doesn't match its type"
 * (e.g. a Word file renamed to `.pdf`) or "too large once unpacked", which the generic text would get wrong.
 */
internal fun Throwable.toUploadMessage(): UserMessage = when {
    this is AppException.Server && code == 413 -> backendText(userMessage) ?: UserMessage.FileTooLarge
    this is AppException.Server && code == 415 -> backendText(userMessage) ?: UserMessage.FileTypeUnsupported
    this is AppException.Conflict -> backendText(userMessage) ?: UserMessage.DocumentLimitReached
    else -> toUserMessage()
}

private fun backendText(detail: String?): UserMessage? = detail?.takeIf { it.isNotBlank() }?.let(UserMessage::Text)
