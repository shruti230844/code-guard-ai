package com.rha.assistant

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewmodel.compose.viewModel
import com.rha.assistant.data.Repository
import com.rha.assistant.data.SettingsStore
import com.rha.assistant.ui.AppRoot
import com.rha.assistant.ui.AppViewModel
import com.rha.assistant.ui.RhaTheme

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        val repository = Repository(SettingsStore(applicationContext, BuildConfig.DEFAULT_BASE_URL))
        val factory = object : ViewModelProvider.Factory {
            @Suppress("UNCHECKED_CAST")
            override fun <T : ViewModel> create(modelClass: Class<T>): T = AppViewModel(repository) as T
        }
        setContent {
            RhaTheme {
                val vm: AppViewModel = viewModel(factory = factory)
                AppRoot(vm)
            }
        }
    }
}
