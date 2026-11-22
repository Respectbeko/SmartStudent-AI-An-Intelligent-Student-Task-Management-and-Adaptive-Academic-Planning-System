package com.smartstudent.ai

import android.app.Application
import com.smartstudent.ai.di.AppContainer
import com.smartstudent.ai.di.DefaultAppContainer

class SmartStudentApplication : Application() {
    val container: AppContainer by lazy { DefaultAppContainer(this) }
}
