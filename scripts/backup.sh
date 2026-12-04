#!/usr/bin/env bash
set -euo pipefail

mkdir -p backups
file="backups/monitor-$(date -u +%Y%m%dT%H%M%SZ).dump"

docker compose exec -T db pg_dump -U monitor -Fc monitor > "$file"
find backups -name 'monitor-*.dump' -mtime +14 -delete

echo "$file ($(du -h "$file" | cut -f1))"