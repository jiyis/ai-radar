package com.airadar.app

import android.Manifest
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.core.content.ContextCompat
import androidx.lifecycle.viewmodel.compose.viewModel
import com.airadar.app.data.RadarRepository
import com.airadar.app.notify.DigestWorker
import com.airadar.app.ui.RadarScreen
import com.airadar.app.ui.RadarViewModel
import com.airadar.app.ui.theme.AIRadarTheme

class MainActivity : ComponentActivity() {

    private val notificationPermission = registerForActivityResult(ActivityResultContracts.RequestPermission()) { }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()

        val notifyEnabled = RadarRepository(this).getNotifyEnabled()
        DigestWorker.schedule(this, notifyEnabled)
        if (notifyEnabled && Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
            ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) {
            notificationPermission.launch(Manifest.permission.POST_NOTIFICATIONS)
        }

        setContent {
            val viewModel: RadarViewModel = viewModel()
            val state by viewModel.uiState.collectAsState()
            AIRadarTheme(darkThemeOverride = state.darkModeOverride) {
                RadarScreen(viewModel = viewModel)
            }
        }
    }
}
