# Start here (Windows)

This folder is the **complete v2 project**: your v1 code upgraded, plus the new backend, dashboard, Android app, Podman files, GitHub Actions and docs.

## 1. Put it in your repository
1. On Windows, open your existing v1 repository folder (clone it from GitHub if needed) and run `git checkout -b v2`.
2. Copy **everything** from this folder into it, overwriting the v1 files. v1 modules are kept inside; `Dockerfile` was replaced by `Containerfile`, so delete the old `Dockerfile` if it is still there.
3. Run `git add -A` and `git commit -m "v2: LangChain/LangGraph RAG, incremental KB updates, Podman, Android, CI/CD"`.

## 2. Run it locally
Follow `docs/DEPLOYMENT.md` §1. In short:
```powershell
Copy-Item .env.example .env        # edit it
ollama pull nomic-embed-text
podman compose -f compose.yaml -f compose.dev.yaml up -d --build
podman compose -f compose.yaml -f compose.dev.yaml exec api python -m scripts.index_repo --mode full
```
Then open http://127.0.0.1:8000/app.

## 3. Hand it to Antigravity (optional)
Open the folder in Antigravity and paste:
> Read AGENTS.md and docs/CHECKLIST.md. Do "Next tasks" item 1 only. Show me real command output, and ask before installing anything.

Then continue with item 2, item 3, and so on.

## 4. What still needs you
The items marked ⬜ or 🟦 in `docs/CHECKLIST.md`:
- running the stack on your PC
- GitHub Actions runs
- building the Android app
- measuring real latency and evaluation results
- the live server
- slides
