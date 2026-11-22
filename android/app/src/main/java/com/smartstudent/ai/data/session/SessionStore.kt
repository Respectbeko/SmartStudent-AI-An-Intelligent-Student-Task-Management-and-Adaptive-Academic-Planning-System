package com.smartstudent.ai.data.session

import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.core.handlers.ReplaceFileCorruptionHandler
import androidx.datastore.preferences.core.PreferenceDataStoreFactory
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.emptyPreferences
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStoreFile
import com.smartstudent.ai.domain.model.Session
import com.smartstudent.ai.domain.model.User
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.catch
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.stateIn
import java.io.IOException

sealed interface SessionState {
    /** The stored session hasn't been read yet (only right after the app starts). */
    data object Loading : SessionState
    data object SignedOut : SessionState
    data class SignedIn(val session: Session) : SessionState
}

/** Keeps the signed-in session on this device. */
interface SessionStore {
    val state: StateFlow<SessionState>

    suspend fun save(session: Session)

    /**
     * Signs out. With [onlyToken], only clears the session if it still holds that token, so a late
     * `401` for an old token can't sign out a newer session.
     */
    suspend fun clear(onlyToken: String? = null)
}

/** The token to send with requests, or null while signed out. */
val SessionStore.currentToken: String?
    get() = (state.value as? SessionState.SignedIn)?.session?.accessToken

/**
 * Stores the session with Jetpack DataStore in the app's private files. Those files are excluded from
 * cloud backup and device transfer (`data_extraction_rules.xml`, `backup_rules.xml`).
 */
class DataStoreSessionStore(
    private val dataStore: DataStore<Preferences>,
    scope: CoroutineScope,
) : SessionStore {

    override val state: StateFlow<SessionState> = dataStore.data
        // A read error means "nothing stored"; the student signs in again.
        .catch { e -> if (e is IOException) emit(emptyPreferences()) else throw e }
        .map { it.toSessionState() }
        .stateIn(scope, SharingStarted.Eagerly, SessionState.Loading)

    override suspend fun save(session: Session) {
        dataStore.edit { prefs ->
            prefs[TOKEN] = session.accessToken
            prefs[USER_ID] = session.user.id
            prefs[EMAIL] = session.user.email
            prefs[FULL_NAME] = session.user.fullName
        }
    }

    override suspend fun clear(onlyToken: String?) {
        dataStore.edit { prefs ->
            if (onlyToken == null || prefs[TOKEN] == onlyToken) prefs.clear()
        }
    }

    private fun Preferences.toSessionState(): SessionState {
        val token = this[TOKEN]
        val id = this[USER_ID]
        if (token.isNullOrBlank() || id == null) return SessionState.SignedOut
        return SessionState.SignedIn(Session(token, User(id, this[EMAIL].orEmpty(), this[FULL_NAME].orEmpty())))
    }

    companion object {
        private val TOKEN = stringPreferencesKey("access_token")
        private val USER_ID = stringPreferencesKey("user_id")
        private val EMAIL = stringPreferencesKey("email")
        private val FULL_NAME = stringPreferencesKey("full_name")

        /** Call once per process: DataStore allows only one instance per file. */
        fun create(context: Context, scope: CoroutineScope): DataStoreSessionStore = DataStoreSessionStore(
            PreferenceDataStoreFactory.create(
                corruptionHandler = ReplaceFileCorruptionHandler { emptyPreferences() },
                scope = scope,
                produceFile = { context.preferencesDataStoreFile("session") },
            ),
            scope,
        )
    }
}
