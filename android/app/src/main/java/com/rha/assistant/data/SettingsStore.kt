package com.rha.assistant.data

import android.content.Context
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import kotlinx.coroutines.flow.first

private val Context.dataStore by preferencesDataStore(name = "rha_settings")

/** Server URL and tokens. The app is in private storage; allowBackup=false keeps tokens off backups. */
class SettingsStore(private val context: Context, private val defaultBaseUrl: String) {
    private val baseUrlKey = stringPreferencesKey("base_url")
    private val accessKey = stringPreferencesKey("access_token")
    private val refreshKey = stringPreferencesKey("refresh_token")

    suspend fun baseUrl(): String = context.dataStore.data.first()[baseUrlKey] ?: defaultBaseUrl
    suspend fun accessToken(): String? = context.dataStore.data.first()[accessKey]
    suspend fun refreshToken(): String? = context.dataStore.data.first()[refreshKey]

    suspend fun setBaseUrl(url: String) {
        val normalized = if (url.endsWith("/")) url else "$url/"
        context.dataStore.edit { it[baseUrlKey] = normalized }
    }

    suspend fun saveTokens(access: String, refresh: String) {
        context.dataStore.edit { it[accessKey] = access; it[refreshKey] = refresh }
    }

    suspend fun clearTokens() {
        context.dataStore.edit { it.remove(accessKey); it.remove(refreshKey) }
    }
}
