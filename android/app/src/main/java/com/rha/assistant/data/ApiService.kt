package com.rha.assistant.data

import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.POST
import retrofit2.http.Query

/** REST endpoints of the FastAPI backend (same API as the web dashboard). */
interface ApiService {
    @POST("api/auth/login")
    suspend fun login(@Body body: Credentials): TokenResponse

    @POST("api/auth/register")
    suspend fun register(@Body body: Credentials): MeResponse

    @POST("api/auth/refresh")
    suspend fun refresh(@Body body: RefreshRequest): TokenResponse

    @GET("api/auth/me")
    suspend fun me(): MeResponse

    @GET("api/kb/status")
    suspend fun kbStatus(): KbStatus

    @POST("api/kb/reindex")
    suspend fun reindex(@Query("mode") mode: String = "incremental"): kotlinx.serialization.json.JsonObject

    @GET("api/commits")
    suspend fun commits(@Query("limit") limit: Int = 50, @Query("file_path") filePath: String? = null): CommitsResponse

    @POST("api/feedback")
    suspend fun feedback(@Body body: FeedbackRequest): kotlinx.serialization.json.JsonObject
}
