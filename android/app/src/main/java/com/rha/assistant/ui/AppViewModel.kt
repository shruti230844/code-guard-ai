package com.rha.assistant.ui

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.rha.assistant.data.Commit
import com.rha.assistant.data.Evidence
import com.rha.assistant.data.KbStatus
import com.rha.assistant.data.Repository
import com.rha.assistant.data.Turn
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import retrofit2.HttpException

data class ChatMessage(
    val role: String,
    val text: String,
    val evidence: List<Evidence> = emptyList(),
    val status: String? = null,
    val intent: String? = null,
    val citationsValid: Boolean? = null,
    val ttftMs: Double? = null,
    val totalMs: Double? = null,
    val cacheHit: Boolean = false,
    val queryId: Int? = null,
    val error: Boolean = false,
)

data class UiState(
    val loggedIn: Boolean? = null, // null = still checking
    val baseUrl: String = "",
    val busy: Boolean = false,
    val error: String? = null,
    val messages: List<ChatMessage> = emptyList(),
    val commits: List<Commit> = emptyList(),
    val kb: KbStatus? = null,
)

class AppViewModel(private val repo: Repository) : ViewModel() {
    private val _state = MutableStateFlow(UiState())
    val state: StateFlow<UiState> = _state

    init {
        viewModelScope.launch {
            _state.update { it.copy(baseUrl = repo.baseUrl()) }
            checkSession()
        }
    }

    private fun friendly(t: Throwable): String = when (t) {
        is HttpException -> when (t.code()) {
            401 -> "Invalid username or password"
            403 -> "Not allowed"
            409 -> "Username already exists"
            429 -> "Too many attempts, wait a minute"
            else -> "Server error ${t.code()}"
        }
        else -> t.message ?: "Network error — check the server URL in Settings"
    }

    fun checkSession() = viewModelScope.launch {
        val me = runCatching { repo.me() }.getOrNull()
        _state.update { it.copy(loggedIn = me != null && (me.username != null || !me.authRequired)) }
    }

    fun login(user: String, password: String) = viewModelScope.launch {
        _state.update { it.copy(busy = true, error = null) }
        runCatching { repo.login(user.trim(), password) }
            .onSuccess { _state.update { it.copy(busy = false, loggedIn = true) } }
            .onFailure { e -> _state.update { it.copy(busy = false, error = friendly(e)) } }
    }

    fun register(user: String, password: String) = viewModelScope.launch {
        _state.update { it.copy(busy = true, error = null) }
        runCatching { repo.register(user.trim(), password) }
            .onSuccess { login(user, password) }
            .onFailure { e -> _state.update { it.copy(busy = false, error = friendly(e)) } }
    }

    fun logout() = viewModelScope.launch {
        repo.logout()
        _state.update { UiState(loggedIn = false, baseUrl = it.baseUrl) }
    }

    fun setBaseUrl(url: String) = viewModelScope.launch {
        repo.setBaseUrl(url.trim())
        _state.update { it.copy(baseUrl = repo.baseUrl()) }
        checkSession()
    }

    fun ask(question: String) {
        if (question.isBlank() || _state.value.busy) return
        val history = _state.value.messages.filter { !it.error }.takeLast(6).map { Turn(it.role, it.text.take(600)) }
        _state.update {
            it.copy(busy = true, messages = it.messages + ChatMessage("user", question) + ChatMessage("assistant", "", status = "Searching…"))
        }
        viewModelScope.launch {
            repo.ask(question, history).collect { event ->
                updateLast { msg ->
                    when (event.type) {
                        "status" -> msg.copy(status = if (event.stage == "generating") "Generating…" else "Searching (${event.intent ?: ""})…", intent = event.intent ?: msg.intent)
                        "evidence" -> msg.copy(evidence = event.evidence.orEmpty())
                        "token" -> msg.copy(text = msg.text + event.text.orEmpty(), status = null)
                        "done" -> msg.copy(
                            text = event.answer ?: msg.text, status = null, intent = event.intent,
                            evidence = event.evidence ?: msg.evidence, citationsValid = event.citations?.valid,
                            ttftMs = event.timings["ttft_ms"], totalMs = event.timings["total_ms"],
                            cacheHit = event.cacheHit, queryId = event.queryId,
                        )
                        "error" -> msg.copy(text = event.message ?: "Error", status = null, error = true)
                        else -> msg
                    }
                }
            }
            _state.update { it.copy(busy = false) }
        }
    }

    private fun updateLast(transform: (ChatMessage) -> ChatMessage) = _state.update {
        if (it.messages.isEmpty()) it else it.copy(messages = it.messages.dropLast(1) + transform(it.messages.last()))
    }

    fun feedback(queryId: Int, rating: Int) = viewModelScope.launch { runCatching { repo.feedback(queryId, rating) } }

    fun loadCommits(filePath: String? = null) = viewModelScope.launch {
        runCatching { repo.commits(filePath) }
            .onSuccess { r -> _state.update { it.copy(commits = r.commits, error = null) } }
            .onFailure { e -> _state.update { it.copy(error = friendly(e)) } }
    }

    fun loadKb() = viewModelScope.launch {
        runCatching { repo.kbStatus() }
            .onSuccess { k -> _state.update { it.copy(kb = k, error = null) } }
            .onFailure { e -> _state.update { it.copy(error = friendly(e)) } }
    }

    fun reindex() = viewModelScope.launch { runCatching { repo.reindex() }; loadKb() }
}
