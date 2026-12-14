package com.airadar.app

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.lifecycle.viewmodel.compose.viewModel
import com.airadar.app.ui.RadarScreen
import com.airadar.app.ui.RadarViewModel
import com.airadar.app.ui.theme.AIRadarTheme

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            val viewModel: RadarViewModel = viewModel()
            val state by viewModel.uiState.collectAsState()
            AIRadarTheme(darkThemeOverride = state.darkModeOverride) {
                RadarScreen(viewModel = viewModel)
            }
        }
    }
}
