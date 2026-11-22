package com.smartstudent.ai.testing

import com.smartstudent.ai.data.session.SessionState
import com.smartstudent.ai.data.session.SessionStore
import com.smartstudent.ai.domain.model.Session
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow

/** A [SessionStore] without storage, for tests. */
class InMemorySessionStore(initial: SessionState = SessionState.SignedOut) : SessionStore {
    private val _state = MutableStateFlow(initial)
    override val state: StateFlow<SessionState> = _state

    val session: Session? get() = (_state.value as? SessionState.SignedIn)?.session

    override suspend fun save(session: Session) {
        _state.value = SessionState.SignedIn(session)
    }

    override suspend fun clear(onlyToken: String?) {
        if (onlyToken == null || session?.accessToken == onlyToken) _state.value = SessionState.SignedOut
    }
}
