package com.rha.assistant.data

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
data class Credentials(val username: String, val password: String)

@Serializable
data class RefreshRequest(@SerialName("refresh_token") val refreshToken: String)

@Serializable
data class TokenResponse(
    @SerialName("access_token") val accessToken: String,
    @SerialName("refresh_token") val refreshToken: String,
    @SerialName("expires_in") val expiresIn: Int = 0,
    val role: String? = null,
)

@Serializable
data class MeResponse(val username: String? = null, val role: String? = null, @SerialName("auth_required") val authRequired: Boolean = false)

@Serializable
data class Turn(val role: String, val content: String)

@Serializable
data class ChatRequest(val question: String, val history: List<Turn> = emptyList(), @SerialName("use_cache") val useCache: Boolean = true)

@Serializable
data class Evidence(
    val id: String,
    @SerialName("source_type") val sourceType: String,
    @SerialName("file_path") val filePath: String? = null,
    @SerialName("start_line") val startLine: Int? = null,
    @SerialName("end_line") val endLine: Int? = null,
    val symbol: String? = null,
    @SerialName("commit_sha") val commitSha: String? = null,
    val number: Int? = null,
    val author: String? = null,
    val date: String? = null,
    val message: String? = null,
    val url: String? = null,
    val text: String = "",
) {
    /** Short label such as "mailer.py:10-20", "commit 1a2b3c4d" or "PR #8". */
    val label: String
        get() = when {
            commitSha != null && sourceType.contains("commit") -> "commit ${commitSha.take(8)}"
            number != null -> (if (sourceType.contains("pull")) "PR #" else "issue #") + number
            filePath != null && startLine != null -> "$filePath:$startLine-$endLine"
            filePath != null -> filePath
            else -> sourceType
        }
}

@Serializable
data class Citations(val cited: List<String> = emptyList(), val invalid: List<String> = emptyList(), val valid: Boolean = true)

/** One Server-Sent Event from POST /api/chat/stream. Fields depend on [type]. */
@Serializable
data class StreamEvent(
    val type: String,
    val stage: String? = null,
    val intent: String? = null,
    val text: String? = null,
    val message: String? = null,
    val answer: String? = null,
    val evidence: List<Evidence>? = null,
    val citations: Citations? = null,
    val model: String? = null,
    @SerialName("cache_hit") val cacheHit: Boolean = false,
    val timings: Map<String, Double> = emptyMap(),
    @SerialName("query_id") val queryId: Int? = null,
)

@Serializable
data class Commit(
    val sha: String,
    @SerialName("short_sha") val shortSha: String,
    val author: String? = null,
    val date: String? = null,
    val message: String? = null,
    val files: List<String> = emptyList(),
)

@Serializable
data class CommitsResponse(val repository: String, val commits: List<Commit>)

@Serializable
data class RepoState(
    @SerialName("last_indexed_sha") val lastIndexedSha: String? = null,
    @SerialName("last_indexed_at") val lastIndexedAt: String? = null,
    @SerialName("chunk_count") val chunkCount: Int = 0,
)

@Serializable
data class Job(
    val id: Int,
    val kind: String,
    val trigger: String,
    val status: String,
    val error: String? = null,
    @SerialName("created_at") val createdAt: String,
)

@Serializable
data class KbStatus(
    val repository: String,
    val branch: String,
    val state: RepoState? = null,
    @SerialName("cache_backend") val cacheBackend: String = "",
    val jobs: List<Job> = emptyList(),
)

@Serializable
data class FeedbackRequest(@SerialName("query_id") val queryId: Int, val rating: Int)
