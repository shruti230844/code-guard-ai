#!/usr/bin/env bash
# Nightly backup of SQLite, Chroma and Redis volumes (run from cron or a systemd timer).
#   0 2 * * * /home/deploy/rha/deploy/backup.sh >> /home/deploy/rha/deploy/backups/backup.log 2>&1
set -euo pipefail
cd "$(dirname "$0")/.."
DEST="deploy/backups/$(date +%Y%m%d-%H%M%S)"
mkdir -p "$DEST"

compose() { podman compose -f compose.yaml -f compose.prod.yaml "$@"; }

# consistent SQLite copy using SQLite's own backup API
compose exec -T api python -c "import sqlite3; s=sqlite3.connect('/app/data/app.db'); d=sqlite3.connect('/app/data/app.backup.db'); s.backup(d); d.close()"
compose exec -T api cat /app/data/app.backup.db > "$DEST/app.db"

for volume in rha_chroma_data rha_redis_data; do
  podman volume export "$volume" | gzip > "$DEST/${volume}.tar.gz"
done

# keep the 7 most recent backups
ls -1dt deploy/backups/*/ | tail -n +8 | xargs -r rm -rf
echo "Backup written to $DEST"
