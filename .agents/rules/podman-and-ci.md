---
trigger: glob
globs: Containerfile,compose*.yaml,.github/**,deploy/**
description: Container and CI rules
---

# Podman and CI rules
- Use Podman only: `Containerfile`, `compose.yaml`, `podman compose`, `podman build` / buildah in CI. No Docker Desktop.
- Pin exact image tags (no `latest`). Every service gets a healthcheck, a restart policy and a named volume for its data. Run as a non-root user where possible. No `--network host`.
- Expose only Caddy (80/443) in production. Chroma and Redis stay on the internal network.
- Secrets come from `.env` or GitHub secrets. Never bake them into images or print them in logs.
- GitHub Actions: minimal `permissions:`, never `pull_request_target` with untrusted code, and pinned action versions. AI workflows run only on a maintainer-applied label and only open **draft** PRs.
