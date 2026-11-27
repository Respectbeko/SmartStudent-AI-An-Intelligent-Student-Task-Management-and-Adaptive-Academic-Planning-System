package com.smartstudent.ai.di

import android.content.Context
import androidx.lifecycle.ViewModelProvider.AndroidViewModelFactory.Companion.APPLICATION_KEY
import androidx.lifecycle.viewmodel.CreationExtras
import com.smartstudent.ai.BuildConfig
import com.smartstudent.ai.SmartStudentApplication
import com.smartstudent.ai.data.files.ContentResolverFileReader
import com.smartstudent.ai.data.files.PickedFileReader
import com.smartstudent.ai.data.remote.NetworkModule
import com.smartstudent.ai.data.remote.api.AuthApi
import com.smartstudent.ai.data.remote.api.AvailabilityApi
import com.smartstudent.ai.data.remote.api.ChatApi
import com.smartstudent.ai.data.remote.api.DocumentApi
import com.smartstudent.ai.data.remote.api.JobApi
import com.smartstudent.ai.data.remote.api.StudyPlanApi
import com.smartstudent.ai.data.remote.api.TaskApi
import com.smartstudent.ai.data.repository.AcademicAssistantRepository
import com.smartstudent.ai.data.repository.AuthRepository
import com.smartstudent.ai.data.repository.AvailabilityRepository
import com.smartstudent.ai.data.repository.ChatRepository
import com.smartstudent.ai.data.repository.DocumentRepository
import com.smartstudent.ai.data.repository.FakeAuthRepository
import com.smartstudent.ai.data.repository.FakeAvailabilityRepository
import com.smartstudent.ai.data.repository.FakeDocumentRepository
import com.smartstudent.ai.data.repository.FakeStudyPlanRepository
import com.smartstudent.ai.data.repository.FakeTaskRepository
import com.smartstudent.ai.data.repository.NetworkAcademicAssistantRepository
import com.smartstudent.ai.data.repository.NetworkAuthRepository
import com.smartstudent.ai.data.repository.NetworkAvailabilityRepository
import com.smartstudent.ai.data.repository.NetworkChatRepository
import com.smartstudent.ai.data.repository.NetworkDocumentRepository
import com.smartstudent.ai.data.repository.NetworkStudyPlanRepository
import com.smartstudent.ai.data.repository.NetworkTaskRepository
import com.smartstudent.ai.data.repository.StudyPlanRepository
import com.smartstudent.ai.data.repository.TaskRepository
import com.smartstudent.ai.data.repository.UnavailableAcademicAssistantRepository
import com.smartstudent.ai.data.repository.UnavailableChatRepository
import com.smartstudent.ai.data.repository.clearTasksOnSignOut
import com.smartstudent.ai.data.session.DataStoreSessionStore
import com.smartstudent.ai.data.session.SessionStore
import com.smartstudent.ai.data.session.currentToken
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import retrofit2.Retrofit
import retrofit2.create

/** Manual dependency container, created once per process in [SmartStudentApplication]. */
interface AppContainer {
    val sessionStore: SessionStore
    val authRepository: AuthRepository
    val taskRepository: TaskRepository
    val chatRepository: ChatRepository
    val studyPlanRepository: StudyPlanRepository
    val availabilityRepository: AvailabilityRepository
    val documentRepository: DocumentRepository
    val academicAssistantRepository: AcademicAssistantRepository
    val pickedFileReader: PickedFileReader
}

class DefaultAppContainer(context: Context) : AppContainer {
    private val appContext: Context = context.applicationContext

    /** Lives as long as the process; for work that must outlast a screen (storing the session). */
    private val appScope = CoroutineScope(SupervisorJob() + Dispatchers.Default)

    override val sessionStore: SessionStore = DataStoreSessionStore.create(context.applicationContext, appScope)

    private val retrofit: Retrofit by lazy {
        NetworkModule.createRetrofit(
            baseUrl = BuildConfig.API_BASE_URL,
            tokenProvider = { sessionStore.currentToken },
            enableLogging = BuildConfig.DEBUG,
            // The token was rejected: sign out, which brings the student back to the sign-in screen.
            onUnauthorized = { token -> appScope.launch { sessionStore.clear(onlyToken = token) } },
        )
    }

    override val authRepository: AuthRepository by lazy {
        if (BuildConfig.USE_BACKEND) NetworkAuthRepository(retrofit.create<AuthApi>(), sessionStore) else FakeAuthRepository(sessionStore)
    }

    // Sample data until the backend task endpoints run (USE_BACKEND is false by default).
    override val taskRepository: TaskRepository by lazy {
        if (BuildConfig.USE_BACKEND) {
            NetworkTaskRepository(retrofit.create<TaskApi>()).also { appScope.clearTasksOnSignOut(it, sessionStore.state) }
        } else {
            FakeTaskRepository()
        }
    }

    // No fake AI replies: without the backend, every send reports "not connected".
    override val chatRepository: ChatRepository by lazy {
        if (BuildConfig.USE_BACKEND) NetworkChatRepository(retrofit.create<ChatApi>()) else UnavailableChatRepository()
    }

    override val availabilityRepository: AvailabilityRepository by lazy {
        if (BuildConfig.USE_BACKEND) NetworkAvailabilityRepository(retrofit.create<AvailabilityApi>()) else FakeAvailabilityRepository()
    }

    // Without the backend, plans come from a simple scheduler on the device and say so in their summary.
    override val studyPlanRepository: StudyPlanRepository by lazy {
        if (BuildConfig.USE_BACKEND) {
            NetworkStudyPlanRepository(retrofit.create<StudyPlanApi>(), retrofit.create<JobApi>())
        } else {
            FakeStudyPlanRepository(taskRepository, availabilityRepository)
        }
    }

    // Without the backend, documents stay on this device and become "ready" after a moment; nothing reads them.
    override val documentRepository: DocumentRepository by lazy {
        if (BuildConfig.USE_BACKEND) NetworkDocumentRepository(retrofit.create<DocumentApi>()) else FakeDocumentRepository()
    }

    // No fake AI answers: without the backend, every question reports "not connected", like the chat.
    override val academicAssistantRepository: AcademicAssistantRepository by lazy {
        if (BuildConfig.USE_BACKEND) NetworkAcademicAssistantRepository(retrofit.create<DocumentApi>()) else UnavailableAcademicAssistantRepository()
    }

    override val pickedFileReader: PickedFileReader by lazy { ContentResolverFileReader(appContext) }
}

/** Lets ViewModel factories reach the container: `initializer { MyViewModel(appContainer().x) }`. */
fun CreationExtras.appContainer(): AppContainer =
    (checkNotNull(this[APPLICATION_KEY]) as SmartStudentApplication).container
