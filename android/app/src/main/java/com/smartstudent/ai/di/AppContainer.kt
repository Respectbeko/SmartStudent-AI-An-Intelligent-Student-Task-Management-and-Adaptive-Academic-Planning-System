package com.smartstudent.ai.di

import androidx.lifecycle.ViewModelProvider.AndroidViewModelFactory.Companion.APPLICATION_KEY
import androidx.lifecycle.viewmodel.CreationExtras
import com.smartstudent.ai.SmartStudentApplication
import com.smartstudent.ai.data.repository.FakeTaskRepository
import com.smartstudent.ai.data.repository.TaskRepository

/** Manual dependency container, created once per process in [SmartStudentApplication]. */
interface AppContainer {
    val taskRepository: TaskRepository
}

class DefaultAppContainer : AppContainer {
    // Sample data until the backend task endpoints exist; swap in a Retrofit-backed repository then.
    override val taskRepository: TaskRepository by lazy { FakeTaskRepository() }
}

/** Lets ViewModel factories reach the container: `initializer { MyViewModel(appContainer().x) }`. */
fun CreationExtras.appContainer(): AppContainer =
    (checkNotNull(this[APPLICATION_KEY]) as SmartStudentApplication).container
