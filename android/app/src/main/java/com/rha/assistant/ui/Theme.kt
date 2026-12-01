package com.rha.assistant.ui

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

private val Light = lightColorScheme(primary = Color(0xFF2457D6), secondaryContainer = Color(0xFFE8EEFC))
private val Dark = darkColorScheme(primary = Color(0xFF7AA2FF), secondaryContainer = Color(0xFF1D2740))

@Composable
fun RhaTheme(content: @Composable () -> Unit) {
    MaterialTheme(colorScheme = if (isSystemInDarkTheme()) Dark else Light, content = content)
}
