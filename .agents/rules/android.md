---
trigger: glob
globs: android/**
description: Android app rules
---

# Android rules
- Use Kotlin, Jetpack Compose with Material 3, MVVM, Retrofit with OkHttp (SSE for streaming), and DataStore for tokens.
- Call only the existing backend API. Do not duplicate business logic in the app.
- Debug builds may use cleartext to `10.0.2.2`. Release builds use HTTPS only. Never put secrets in the APK.
- Write unit tests for ViewModels (JUnit + MockK) and API contract tests with MockWebServer.
