# Run the project in VS Code (Windows, no containers)

Containers (Podman) are only needed for the production-style stack. For development, run it directly. Redis is optional (an in-process cache is used when `REDIS_URL` is empty) and ChromaDB runs embedded (`CHROMA_MODE=persistent`).

## Prerequisites
Python 3.12, Git, Ollama for Windows, VS Code with the extensions it recommends when you open the folder.

## Steps
1. Open the project folder in VS Code (`File > Open Folder`).
2. Run the task **Setup (venv + install)** (`Terminal > Run Task`), or in a terminal:
   `powershell -ExecutionPolicy Bypass -File scripts/setup_local.ps1`
3. Edit `.env` (created for you). Minimum for a local run:
   - `GITHUB_OWNER` and `GITHUB_REPO` set to the repository you want to question.
   - `GITHUB_TOKEN` is optional but avoids GitHub's low anonymous rate limit.
   - `LLM_PROVIDER=ollama` (default), or `openai` with `OPENAI_API_KEY` and `OPENAI_BASE_URL` for Groq/Gemini.
4. Pull models: `ollama pull nomic-embed-text` and, for local answers, `ollama pull llama3.2:1b`.
5. Run the tests: task **Tests**. Lint: task **Lint (ruff)**.
6. Build the knowledge base: `.\.venv\Scripts\python.exe -m scripts.index_repo --mode full`
7. Press **F5**, choose **API (uvicorn, reload)**. Open http://127.0.0.1:8000/app (dashboard) or http://127.0.0.1:8000/docs.

## If something fails
| Symptom | Likely cause |
|---|---|
| `Python 3.12 not found` from `setup_local.ps1` | No 3.12 interpreter via `py`, PATH or uv. Install Python 3.12 (python.org or `uv python install 3.12`) |
| `pip install` cannot find a version | Copy the exact error and send it; do not edit pins blindly |
| Embedding or answer requests time out | Ollama is not running or the model was not pulled |
| Indexing fails with 403 from GitHub | Anonymous rate limit: set `GITHUB_TOKEN` |
| Imports fail in VS Code | The interpreter is not `.venv` (`Ctrl+Shift+P > Python: Select Interpreter`) |
