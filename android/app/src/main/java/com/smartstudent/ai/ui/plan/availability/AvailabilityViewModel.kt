package com.smartstudent.ai.ui.plan.availability

import androidx.lifecycle.SavedStateHandle
import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.createSavedStateHandle
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import com.smartstudent.ai.data.repository.AvailabilityRepository
import com.smartstudent.ai.di.appContainer
import com.smartstudent.ai.domain.model.AvailabilityOrder
import com.smartstudent.ai.domain.model.AvailabilitySlot
import com.smartstudent.ai.ui.common.UiState
import com.smartstudent.ai.ui.common.UserMessage
import com.smartstudent.ai.ui.common.toUserMessage
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import java.time.DayOfWeek
import java.time.LocalTime

data class AvailabilityUiState(
    /** Loading/Error while the free times are fetched; Success once they can be edited. */
    val load: UiState<Unit> = UiState.Loading,
    val slots: List<AvailabilitySlot> = emptyList(),
    private val original: List<AvailabilitySlot> = slots,
    val isSaving: Boolean = false,
    val saveError: UserMessage? = null,
    /** True once saved; the screen then closes. */
    val saved: Boolean = false,
) {
    val hasUnsavedChanges: Boolean get() = !saved && slots != original
    val canEdit: Boolean get() = load is UiState.Success && !isSaving && !saved
    val canSave: Boolean get() = canEdit && hasUnsavedChanges

    fun slotsOn(day: DayOfWeek): List<AvailabilitySlot> = slots.filter { it.day == day }

    internal fun loaded(original: List<AvailabilitySlot>, slots: List<AvailabilitySlot> = original) =
        copy(load = UiState.Success(Unit), slots = slots, original = original)
}

/** Edits the student's weekly free times. Unsaved edits are kept in [savedState], so they survive process death. */
class AvailabilityViewModel(
    private val repository: AvailabilityRepository,
    private val savedState: SavedStateHandle,
) : ViewModel() {

    private val _uiState = MutableStateFlow(AvailabilityUiState())
    val uiState: StateFlow<AvailabilityUiState> = _uiState.asStateFlow()

    private var loadJob: Job? = null

    init {
        load()
    }

    fun retryLoad() = load()

    /** Adds [slot] and returns null, or returns why it can't be added and changes nothing. */
    fun addSlot(slot: AvailabilitySlot): SlotError? {
        val state = _uiState.value
        if (!state.canEdit) return null
        slotError(slot, state.slots)?.let { return it }
        setSlots((state.slots + slot).sortedWith(AvailabilityOrder))
        return null
    }

    fun removeSlot(slot: AvailabilitySlot) {
        val state = _uiState.value
        if (state.canEdit) setSlots(state.slots - slot)
    }

    fun dismissSaveError() = _uiState.update { it.copy(saveError = null) }

    fun save() {
        val state = _uiState.value
        if (!state.canSave) return
        viewModelScope.launch {
            _uiState.update { it.copy(isSaving = true, saveError = null) }
            try {
                val saved = repository.saveAvailability(state.slots)
                savedState.remove<String>(KEY_SLOTS)
                _uiState.update { it.loaded(original = saved).copy(isSaving = false, saved = true) }
            } catch (e: CancellationException) {
                _uiState.update { it.copy(isSaving = false) }
                throw e
            } catch (e: Exception) {
                _uiState.update { it.copy(isSaving = false, saveError = e.toUserMessage()) }
            }
        }
    }

    private fun load() {
        loadJob?.cancel()
        loadJob = viewModelScope.launch {
            _uiState.update { it.copy(load = UiState.Loading) }
            try {
                val slots = repository.getAvailability().sortedWith(AvailabilityOrder)
                _uiState.update { it.loaded(original = slots, slots = savedState.restoreSlots() ?: slots) }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                _uiState.update { it.copy(load = UiState.Error(e.toUserMessage())) }
            }
        }
    }

    private fun setSlots(slots: List<AvailabilitySlot>) {
        _uiState.update { it.copy(slots = slots) }
        savedState[KEY_SLOTS] = slots.encode()
    }

    companion object {
        val Factory: ViewModelProvider.Factory = viewModelFactory {
            initializer { AvailabilityViewModel(appContainer().availabilityRepository, createSavedStateHandle()) }
        }
    }
}

private const val KEY_SLOTS = "availability.slots"

// Stored as "MONDAY 09:00 12:00;TUESDAY …", a plain string a Bundle can hold. An empty string means "no slots".
private fun List<AvailabilitySlot>.encode(): String = joinToString(";") { "${it.day.name} ${it.start} ${it.end}" }

private fun SavedStateHandle.restoreSlots(): List<AvailabilitySlot>? {
    val encoded = get<String>(KEY_SLOTS) ?: return null
    if (encoded.isEmpty()) return emptyList()
    return encoded.split(";").mapNotNull { entry ->
        val parts = entry.split(" ")
        runCatching { AvailabilitySlot(DayOfWeek.valueOf(parts[0]), LocalTime.parse(parts[1]), LocalTime.parse(parts[2])) }.getOrNull()
    }.sortedWith(AvailabilityOrder)
}
