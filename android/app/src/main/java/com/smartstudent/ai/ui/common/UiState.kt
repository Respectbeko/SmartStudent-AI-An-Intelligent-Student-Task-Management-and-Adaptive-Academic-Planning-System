package com.smartstudent.ai.ui.common

import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.catch
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.onStart

/** The four states every data-driven screen must handle. */
sealed interface UiState<out T> {
    data object Loading : UiState<Nothing>
    data object Empty : UiState<Nothing>
    data class Success<T>(val data: T) : UiState<T>

    /** [message] is user-facing; null means "show the generic error text". */
    data class Error(val message: String? = null) : UiState<Nothing>
}

fun <T, R> UiState<T>.mapSuccess(transform: (T) -> R): UiState<R> = when (this) {
    is UiState.Success -> UiState.Success(transform(data))
    UiState.Loading -> UiState.Loading
    UiState.Empty -> UiState.Empty
    is UiState.Error -> this
}

fun <T> List<T>.toListUiState(): UiState<List<T>> =
    if (isEmpty()) UiState.Empty else UiState.Success(this)

/** Emits Loading first, then Success/Empty for each list, or Error if the upstream throws. */
fun <T> Flow<List<T>>.asListUiState(): Flow<UiState<List<T>>> =
    map { it.toListUiState() }
        .onStart { emit(UiState.Loading) }
        .catch { emit(UiState.Error()) }
