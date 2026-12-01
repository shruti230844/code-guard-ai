#!/usr/bin/env bash
# Restore a backup made by backup.sh.  Usage: ./deploy/restore.sh deploy/backups/<timestamp>
set -euo pipefail
cd "$(dirname "$0")/.."
SRC="${1:?usage: restore.sh <backup-dir>}"
compose() { podman compose -f compose.yaml -f compose.prod.yaml "$@"; }

compose stop api chromadb redis
for volume in rha_chroma_data rha_redis_data; do
  gunzip -c "$SRC/${volume}.tar.gz" | podman volume import "$volume" -
done
compose start redis chromadb api
compose exec -T api sh -c 'cat > /app/data/app.db' < "$SRC/app.db"
compose restart api
echo "Restored from $SRC"
