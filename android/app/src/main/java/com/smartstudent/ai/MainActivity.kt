package com.smartstudent.ai

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.runtime.getValue
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.smartstudent.ai.ui.SmartStudentApp
import com.smartstudent.ai.ui.theme.SmartStudentTheme

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge()
        super.onCreate(savedInstanceState)
        val sessionStore = (application as SmartStudentApplication).container.sessionStore
        setContent {
            val session by sessionStore.state.collectAsStateWithLifecycle()
            SmartStudentTheme {
                SmartStudentApp(session)
            }
        }
    }
}
