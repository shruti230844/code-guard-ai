#!/usr/bin/env bash
# Pull a new API image and restart the stack on the live server (called by deploy.yml).
# Usage: ./deploy/deploy.sh ghcr.io/<owner>/repository-history-assistant:<sha>
set -euo pipefail
cd "$(dirname "$0")/.."

IMAGE="${1:?usage: deploy.sh <image>}"
PREVIOUS="$(grep -E '^API_IMAGE=' .env | cut -d= -f2- || true)"

echo "Deploying $IMAGE (previous: ${PREVIOUS:-none})"
podman pull "$IMAGE"
sed -i "s|^API_IMAGE=.*|API_IMAGE=${IMAGE}|" .env

compose() { podman compose -f compose.yaml -f compose.prod.yaml "$@"; }
compose up -d

for i in $(seq 1 30); do
  if compose exec -T api python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health/ready', timeout=4).status==200 else 1)" 2>/dev/null; then
    echo "Healthy."
    exit 0
  fi
  sleep 3
done

echo "New version is not healthy; rolling back to ${PREVIOUS}" >&2
if [ -n "$PREVIOUS" ]; then
  sed -i "s|^API_IMAGE=.*|API_IMAGE=${PREVIOUS}|" .env
  compose up -d
fi
exit 1
