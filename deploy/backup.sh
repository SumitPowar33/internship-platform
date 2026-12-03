#!/usr/bin/env bash
# Back up the staging database to deploy/backups/ and keep the newest 14 files.
#   ./deploy/backup.sh                      # make a backup
#   ./deploy/backup.sh --restore FILE       # restore a backup (asks first; replaces all data)
# Run daily from cron, for example:  15 3 * * *  /opt/internforge/deploy/backup.sh >> /var/log/internforge-backup.log 2>&1
set -euo pipefail
cd "$(dirname "$0")"
compose() { docker compose --env-file .env.staging -f docker-compose.staging.yml "$@"; }
mkdir -p backups

if [ "${1:-}" = "--restore" ]; then
  file="${2:?give the backup file to restore}"
  [ -f "$file" ] || { echo "No such file: $file" >&2; exit 1; }
  read -r -p "This replaces ALL staging data with $file. Type RESTORE to continue: " answer
  [ "$answer" = "RESTORE" ] || { echo "Cancelled."; exit 1; }
  compose stop api
  gunzip -c "$file" | compose exec -T db psql -U intern -d internship -v ON_ERROR_STOP=1 -q
  compose start api
  echo "Restored $file"
  exit 0
fi

stamp=$(date -u +%Y%m%d-%H%M%S)
out="backups/internship-$stamp.sql.gz"
compose exec -T db pg_dump -U intern -d internship --clean --if-exists --no-owner | gzip > "$out"
[ -s "$out" ] || { echo "Backup is empty: $out" >&2; exit 1; }
echo "Backup written: $out ($(du -h "$out" | cut -f1))"
ls -1t backups/internship-*.sql.gz | tail -n +15 | xargs -r rm --
