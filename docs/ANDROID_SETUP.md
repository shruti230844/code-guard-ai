# Android app setup

Kotlin + Jetpack Compose (Material 3), MVVM, Retrofit + OkHttp (including SSE streaming) and DataStore. It uses the same REST/SSE API as the web dashboard; no business logic lives in the app.

**Status (2026-11-29):**
- **Compiles, and its unit tests pass, in GitHub Actions.** The `ci.yml` job "Android build and unit tests" runs `gradle testDebugUnitTest assembleDebug` with JDK 17 and Gradle 8.9. It reported BUILD SUCCESSFUL on the first compile (run 46192619237) and again on commit `9d7dd83` (run 46193242040).
- **The debug APK is published as the CI artifact `app-debug-apk`.**
- **Not verified:** running the app on an emulator or a phone. The author's laptop has no Android SDK, and the author chose CI builds instead of a local Android Studio install.

## Get the APK built by CI
```powershell
gh run download --repo shruti230844/code-guard-ai --name app-debug-apk --dir android-apk
```
(or open the CI run on GitHub → **Artifacts** → `app-debug-apk`).

## Run it on your own Android phone (USB, no network changes) — not verified yet
Debug builds allow plain HTTP only to `10.0.2.2` and `localhost` (see `network_security_config_debug.xml`), on purpose. On a real phone, use USB port forwarding, so the phone's `localhost` reaches the PC:
1. On the phone, enable **Developer options → USB debugging**. Connect it by USB and accept the prompt.
2. On the PC, with Android **platform-tools** installed (`adb`): `adb install android-apk\app-debug.apk`, then `adb reverse tcp:8000 tcp:8000`.
3. Start the API on the PC (`.\.venv\Scripts\python.exe -m uvicorn backend.main:app --port 8000`).
4. In the app, open **Settings** and set the server URL to `http://localhost:8000/`. Then sign in and ask a question.

## Screens
- **Login / Create account**, with an editable server URL.
- **Ask:** streamed answers, citation chips. Tap a chip to open a bottom sheet with the evidence text and "Open on GitHub"; 👍/👎 feedback.
- **Commits:** indexed timeline, filterable by file.
- **Index:** knowledge-base status, recent jobs, "Update now".
- **Settings:** server URL and log out.

## Run on the emulator (Windows)
1. Install **Android Studio** (it bundles JDK 17). In SDK Manager, install Android 14 (API 34) and an emulator image.
2. Start the backend: `podman compose -f compose.yaml -f compose.dev.yaml up -d`. The API is on `127.0.0.1:8000`, which the emulator sees as **`http://10.0.2.2:8000/`** (the default debug URL).
3. In Android Studio, choose **File → Open** and select the `android/` folder. If it asks for a Gradle wrapper, accept. It uses Gradle 8.9 from `gradle/wrapper/gradle-wrapper.properties`; to create the wrapper scripts from a terminal, run `gradle wrapper --gradle-version 8.9`.
4. Run the **app** configuration on an emulator. Register or sign in, then ask a question.
5. Unit tests: right-click `app/src/test` → Run, or run `./gradlew testDebugUnitTest`.

## Release build for the live server
1. In `app/build.gradle.kts`, set the release `DEFAULT_BASE_URL` to `https://<your-domain>/`. You can also change it in the app's Settings screen.
2. Choose **Build → Generate Signed App Bundle / APK**. Keep the keystore out of git.
3. Release builds allow **HTTPS only** (`network_security_config.xml`). Debug builds allow cleartext only to `10.0.2.2` and `localhost`.

## Security notes
- Tokens are stored in app-private DataStore, and `allowBackup=false` keeps them out of device backups. Access tokens are short-lived, and refresh happens automatically on a 401.
- No API keys are in the APK. LLM and GitHub keys stay on the server.
