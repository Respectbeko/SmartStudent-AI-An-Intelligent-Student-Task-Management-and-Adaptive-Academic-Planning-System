package com.smartstudent.ai.data.repository

import com.smartstudent.ai.data.AppException
import com.smartstudent.ai.data.remote.NetworkModule
import com.smartstudent.ai.data.remote.api.TaskApi
import com.smartstudent.ai.data.remote.apiCall
import com.smartstudent.ai.data.remote.dto.ConfirmProposalsRequest
import com.smartstudent.ai.data.remote.dto.TaskUpdateRequest
import com.smartstudent.ai.data.remote.patchBody
import com.smartstudent.ai.data.remote.toCreateRequest
import com.smartstudent.ai.data.remote.toDomain
import com.smartstudent.ai.data.remote.toDto
import com.smartstudent.ai.data.remote.toPatchBody
import com.smartstudent.ai.data.session.SessionState
import com.smartstudent.ai.domain.model.ConfirmedProposal
import com.smartstudent.ai.domain.model.Task
import com.smartstudent.ai.domain.model.TaskDeadlineOrder
import com.smartstudent.ai.domain.model.TaskDraft
import com.smartstudent.ai.domain.model.TaskStatus
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.emitAll
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.serialization.json.Json
import retrofit2.HttpException
import java.time.ZoneId
import java.util.concurrent.TimeUnit

/** How long tasks received from the backend count as fresh enough to show without another request. */
internal const val TASK_CACHE_FRESH_SECONDS = 30L

/**
 * Tasks from Person J's backend (`tasks` endpoints, contract v0.3). Every failure is an [AppException].
 *
 * Observed flows show an in-memory cache that this repository's own saves keep up to date, so a save or
 * delete shows on every open screen without another request. A screen loads from the backend first unless
 * what it shows was received within [TASK_CACHE_FRESH_SECONDS]: the list from a list load, a task from a
 * load or a save. So Dashboard and Tasks share one list load, and a task opened from the list shows at once.
 * Changes made elsewhere (another device) show after the next load, e.g. reopening the screen later.
 *
 * [zoneProvider] turns the backend's UTC instants into the phone's local time; it's read per call.
 * [nanoTime] is a monotonic clock for freshness; tests pass a fake.
 */
class NetworkTaskRepository(
    private val api: TaskApi,
    private val json: Json = NetworkModule.json,
    private val zoneProvider: () -> ZoneId = ZoneId::systemDefault,
    private val nanoTime: () -> Long = System::nanoTime,
) : TaskRepository {

    /**
     * @property receivedAt when each cached task last came from the backend (a load or a save), by [nanoTime].
     * @property listLoadedAt when the whole list was last loaded, or null.
     * @property saves counts this repository's saves; [savedAt] maps each saved id (deletes too) to the count
     *   of its last save, so a load can tell which tasks were saved while its request was out.
     * @property session changes on [clear]; a load that started in an earlier session is never applied.
     */
    private data class Cache(
        val tasks: Map<String, Task> = emptyMap(),
        val receivedAt: Map<String, Long> = emptyMap(),
        val listLoadedAt: Long? = null,
        val saves: Long = 0,
        val savedAt: Map<String, Long> = emptyMap(),
        val session: Long = 0,
    )

    private val cache = MutableStateFlow(Cache())

    /** One list load at a time: a screen that subscribes during a load waits for it and then uses its result. */
    private val listLoadLock = Mutex()

    override fun observeTasks(): Flow<List<Task>> = flow {
        listLoadLock.withLock {
            if (!isFresh(cache.value.listLoadedAt)) loadList()
        }
        emitAll(cache.map { it.tasks.values.sortedWith(TaskDeadlineOrder) }.distinctUntilChanged())
    }

    /**
     * A list load that ignores freshness. It waits for a load that is already out (the same lock as
     * [observeTasks]) and then loads again, because the student asked for data newer than that load.
     */
    override suspend fun refreshTasks() = listLoadLock.withLock { loadList() }

    override fun observeTask(id: String): Flow<Task?> = flow {
        if (!hasFresh(id)) load(id)
        emitAll(cache.map { it.tasks[id] }.distinctUntilChanged())
    }

    override suspend fun getTask(id: String): Task? = if (hasFresh(id)) cache.value.tasks[id] else load(id)

    override suspend fun createTask(draft: TaskDraft): Task = write { session, zone ->
        apiCall(json) { api.createTask(draft.toCreateRequest(zone)).toDomain(zone) }.also { saved(listOf(it), session) }
    }

    override suspend fun updateTask(id: String, draft: TaskDraft): Task = write { session, zone ->
        forgetIfGone(id, session) {
            apiCall(json) { api.updateTask(id, draft.toPatchBody(zone, json)).toDomain(zone) }.also { saved(listOf(it), session) }
        }
    }

    override suspend fun setStatus(id: String, status: TaskStatus): Task = write { session, zone ->
        forgetIfGone(id, session) {
            apiCall(json) { api.updateTask(id, patchBody(TaskUpdateRequest(status = status.toDto()), json = json)).toDomain(zone) }
                .also { saved(listOf(it), session) }
        }
    }

    override suspend fun deleteTask(id: String) = write { session, _ ->
        try {
            apiCall(json) {
                // Response<Unit> doesn't throw on error codes by itself.
                val response = api.deleteTask(id)
                if (!response.isSuccessful) throw HttpException(response)
            }
        } catch (_: AppException.NotFound) {
            // Already gone (deleted on another device, or a retried delete that went through): that's what the student wanted.
        }
        removed(id, session)
    }

    override suspend fun confirmProposals(proposals: List<ConfirmedProposal>): List<Task> = write { session, zone ->
        apiCall(json) { api.confirmProposals(ConfirmProposalsRequest(proposals.map { it.toDto(zone) })).map { it.toDomain(zone) } }
            .also { saved(it, session) }
    }

    /**
     * Runs a save with the session it started in. A save that's still out when [clear] runs (the student signed
     * out) belongs to the old account, so its result never reaches the new session's cache.
     */
    private inline fun <T> write(block: (session: Long, zone: ZoneId) -> T): T = block(cache.value.session, zoneProvider())

    /**
     * Forgets every cached task, e.g. when the student signs out, so the next account can't see them. A load
     * that is still out for the old account is dropped when it returns, and nothing counts as fresh any more.
     */
    fun clear() = cache.update { Cache(session = it.session + 1) }

    private suspend fun loadList() = loadAndApply(
        // Mapping runs inside apiCall, so a value that breaks the contract (e.g. a due_at without an offset) is a Server error.
        fetch = { apiCall(json) { api.getTasks().map { it.toDomain(zoneProvider()) } } },
        // The list is the full truth: tasks deleted elsewhere drop out of the cache.
        apply = { current, loaded, now ->
            current.copy(tasks = loaded.associateBy { it.id }, receivedAt = loaded.associate { it.id to now }, listLoadedAt = now)
        },
    )

    /** Loads one task into the cache and returns it as cached. Null (and dropped from the cache) when the backend says `404`. */
    private suspend fun load(id: String): Task? {
        loadAndApply(
            fetch = {
                try {
                    apiCall(json) { api.getTask(id).toDomain(zoneProvider()) }
                } catch (_: AppException.NotFound) {
                    null
                }
            },
            apply = { current, task, now ->
                if (task == null) {
                    current.copy(tasks = current.tasks - id, receivedAt = current.receivedAt - id)
                } else {
                    current.copy(tasks = current.tasks + (id to task), receivedAt = current.receivedAt + (id to now))
                }
            },
        )
        return cache.value.tasks[id]
    }

    /**
     * Fetches and applies the result with [apply]. A save that finished while the request was out is newer
     * than the response, so its task keeps the saved value (or stays deleted): a slow list load can't undo
     * "Mark as done". A load that started before [clear] belongs to the old account and is dropped.
     */
    private suspend fun <T> loadAndApply(fetch: suspend () -> T, apply: (Cache, T, Long) -> Cache) {
        val start = cache.value
        val result = fetch()
        val now = nanoTime()
        cache.update { current ->
            if (current.session != start.session) return@update current
            val savedMeanwhile = current.savedAt.filterValues { it > start.saves }.keys
            apply(current, result, now).keepSaved(savedMeanwhile, current)
        }
    }

    /** Puts back the saved state of [ids] from [saved]: the saved task, or no task if it was deleted. */
    private fun Cache.keepSaved(ids: Set<String>, saved: Cache): Cache {
        if (ids.isEmpty()) return this
        var tasks = tasks
        var receivedAt = receivedAt
        for (id in ids) {
            val task = saved.tasks[id]
            val at = saved.receivedAt[id]
            tasks = if (task == null) tasks - id else tasks + (id to task)
            receivedAt = if (at == null) receivedAt - id else receivedAt + (id to at)
        }
        return copy(tasks = tasks, receivedAt = receivedAt)
    }

    private fun saved(tasks: List<Task>, session: Long) {
        val now = nanoTime()
        cache.update { current ->
            if (current.session != session) return@update current
            val count = current.saves + 1
            current.copy(
                tasks = current.tasks + tasks.associateBy { it.id },
                receivedAt = current.receivedAt + tasks.associate { it.id to now },
                saves = count,
                savedAt = current.savedAt + tasks.associate { it.id to count },
            )
        }
    }

    private fun removed(id: String, session: Long) = cache.update { current ->
        if (current.session != session) return@update current
        val count = current.saves + 1
        current.copy(
            tasks = current.tasks - id,
            receivedAt = current.receivedAt - id,
            saves = count,
            savedAt = current.savedAt + (id to count),
        )
    }

    private fun isFresh(receivedAt: Long?): Boolean =
        receivedAt != null && nanoTime() - receivedAt < TimeUnit.SECONDS.toNanos(TASK_CACHE_FRESH_SECONDS)

    private fun hasFresh(id: String): Boolean = cache.value.let { id in it.tasks && isFresh(it.receivedAt[id]) }

    /** A `404` means the task is gone for this student, so open screens stop showing it. The error still propagates. */
    private inline fun <T> forgetIfGone(id: String, session: Long, block: () -> T): T = try {
        block()
    } catch (e: AppException.NotFound) {
        removed(id, session)
        throw e
    }
}

/** Clears [repository] whenever nobody is signed in, for as long as this scope lives. */
fun CoroutineScope.clearTasksOnSignOut(repository: NetworkTaskRepository, session: Flow<SessionState>): Job = launch {
    session.collect { if (it !is SessionState.SignedIn) repository.clear() }
}
