#!/usr/bin/env bash
set -euo pipefail

file="${1:?usage: scripts/verify_backup.sh backups/monitor-XXXX.dump}"
psql_admin() { docker compose exec -T db psql -U monitor -d postgres -v ON_ERROR_STOP=1 "$@"; }

psql_admin -c "DROP DATABASE IF EXISTS monitor_restore_check"
psql_admin -c "CREATE DATABASE monitor_restore_check"
docker compose exec -T db pg_restore -U monitor -d monitor_restore_check --no-owner < "$file"

for table in users services checks incidents subscriptions; do
  restored=$(docker compose exec -T db psql -U monitor -d monitor_restore_check -tA -c "SELECT count(*) FROM $table")
  original=$(docker compose exec -T db psql -U monitor -d monitor -tA -c "SELECT count(*) FROM $table")
  printf '%-14s restored=%-8s live=%s\n' "$table" "$restored" "$original"
done

psql_admin -c "DROP DATABASE monitor_restore_check"
echo "restore check finished"