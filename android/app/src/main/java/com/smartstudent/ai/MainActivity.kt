package com.smartstudent.ai

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import com.smartstudent.ai.ui.SmartStudentApp
import com.smartstudent.ai.ui.theme.SmartStudentTheme

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge()
        super.onCreate(savedInstanceState)
        setContent {
            SmartStudentTheme {
                SmartStudentApp()
            }
        }
    }
}
