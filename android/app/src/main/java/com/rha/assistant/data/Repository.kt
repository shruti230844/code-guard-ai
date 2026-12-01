package com.rha.assistant.data

import retrofit2.converter.kotlinx.serialization.asConverterFactory
import kotlinx.coroutines.channels.awaitClose
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.callbackFlow
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.encodeToString
import okhttp3.Authenticator
import okhttp3.Interceptor
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import okhttp3.Route
import okhttp3.sse.EventSource
import okhttp3.sse.EventSourceListener
import okhttp3.sse.EventSources
import retrofit2.Retrofit
import java.util.concurrent.TimeUnit

/**
 * Single access point to the backend. Adds the JWT to every request, refreshes it on 401,
 * and exposes the streaming chat as a Flow of [StreamEvent].
 */
class Repository(private val settings: SettingsStore) {
    private val jsonType = "application/json".toMediaType()
    private var cachedBaseUrl: String? = null
    private var cachedApi: ApiService? = null

    private val authInterceptor = Interceptor { chain ->
        val token = runBlocking { settings.accessToken() }
        val request = chain.request().newBuilder().apply {
            if (token != null) header("Authorization", "Bearer $token")
        }.build()
        chain.proceed(request)
    }

    private val refreshAuthenticator = object : Authenticator {
        override fun authenticate(route: Route?, response: Response): Request? {
            if (response.request.url.encodedPath.contains("/api/auth/")) return null
            if (response.priorResponse != null) return null // already retried once
            val refreshed = runBlocking { tryRefresh() } ?: return null
            return response.request.newBuilder().header("Authorization", "Bearer $refreshed").build()
        }
    }

    private val http: OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(10, TimeUnit.SECONDS)
        .readTimeout(90, TimeUnit.SECONDS) // streamed answers can take a while on slow models
        .addInterceptor(authInterceptor)
        .authenticator(refreshAuthenticator)
        .build()

    private suspend fun api(): ApiService {
        val base = settings.baseUrl()
        if (cachedApi == null || base != cachedBaseUrl) {
            cachedApi = Retrofit.Builder()
                .baseUrl(base)
                .client(http)
                .addConverterFactory(SseParser.json.asConverterFactory(jsonType))
                .build()
                .create(ApiService::class.java)
            cachedBaseUrl = base
        }
        return cachedApi!!
    }

    private suspend fun tryRefresh(): String? {
        val refresh = settings.refreshToken() ?: return null
        return runCatching { api().refresh(RefreshRequest(refresh)) }.getOrNull()?.also {
            settings.saveTokens(it.accessToken, it.refreshToken)
        }?.accessToken
    }

    suspend fun baseUrl() = settings.baseUrl()
    suspend fun setBaseUrl(url: String) = settings.setBaseUrl(url)

    suspend fun login(username: String, password: String) {
        val tokens = api().login(Credentials(username, password))
        settings.saveTokens(tokens.accessToken, tokens.refreshToken)
    }

    suspend fun register(username: String, password: String) = api().register(Credentials(username, password))
    suspend fun logout() = settings.clearTokens()
    suspend fun me() = api().me()
    suspend fun kbStatus() = api().kbStatus()
    suspend fun reindex() = api().reindex()
    suspend fun commits(filePath: String? = null) = api().commits(filePath = filePath?.ifBlank { null })
    suspend fun feedback(queryId: Int, rating: Int) = api().feedback(FeedbackRequest(queryId, rating))

    /** POST /api/chat/stream and emit each SSE event. */
    fun ask(question: String, history: List<Turn>): Flow<StreamEvent> = callbackFlow {
        val body = SseParser.json.encodeToString(ChatRequest(question, history.takeLast(6))).toRequestBody(jsonType)
        val request = Request.Builder()
            .url(settings.baseUrl() + "api/chat/stream")
            .header("Accept", "text/event-stream")
            .post(body)
            .build()
        val listener = object : EventSourceListener() {
            override fun onEvent(eventSource: EventSource, id: String?, type: String?, data: String) {
                SseParser.parse(data)?.let { trySend(it) }
                if (type == "done" || type == "error") close()
            }

            override fun onFailure(eventSource: EventSource, t: Throwable?, response: Response?) {
                val reason = when (response?.code) {
                    401 -> "Session expired — please log in again"
                    null -> t?.message ?: "Network error"
                    else -> "Server error ${response.code}"
                }
                trySend(StreamEvent(type = "error", message = reason))
                close()
            }

            override fun onClosed(eventSource: EventSource) {
                close()
            }
        }
        val source = EventSources.createFactory(http).newEventSource(request, listener)
        awaitClose { source.cancel() }
    }
}
