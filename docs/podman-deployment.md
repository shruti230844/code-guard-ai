> **Superseded in v2** by `Containerfile`, `compose*.yaml` and [DEPLOYMENT.md](DEPLOYMENT.md). Kept as the record of the v1 setup.

# Podman Deployment — Industry V2

## Overview
Version 2 uses Podman as an alternative container engine.
The existing Dockerfile is retained.

## Verified Environment
- Podman: 5.7.0
- Rootless mode: enabled
- Image: repository-history-assistant:industry-v2
- Backend: FastAPI and Uvicorn
- Local LLM: Ollama
- Working dashboard: http://127.0.0.1:8002

## Build
Run from the project root:

    podman build -t repository-history-assistant:industry-v2 .

## Local Development Run
The tested configuration uses host networking because Ollama
listens on the Ubuntu host at 127.0.0.1:11434.

    podman run -d \
      --name repository-history-assistant-hostnet \
      --network host \
      -e OLLAMA_BASE_URL=http://127.0.0.1:11434 \
      localhost/repository-history-assistant:industry-v2 \
      uvicorn backend.main:app --host 127.0.0.1 --port 8002

## Health Check

    curl -i http://127.0.0.1:8002/api/health

## Query Test

    curl -sS --max-time 90 \
      -X POST http://127.0.0.1:8002/api/query \
      -H "Content-Type: application/json" \
      -d '{"question":"What technologies are used in the AI Email Automation System?"}'

## Verified Results
- Podman image build succeeded.
- Rootless mode was confirmed.
- The health endpoint returned HTTP 200.
- A repository question returned an answer with supporting evidence.

## Limitations and Security
Host networking was used for local VM testing. It reduces network
isolation compared with a dedicated container network and should not
be adopted blindly for production deployment.

Production readiness still requires a more isolated network design,
secure secret handling, repository access controls, monitoring,
and remote CI validation.
