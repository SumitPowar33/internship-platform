#!/usr/bin/env bash
# Deploy or update staging on the server. Safe to run again: it only rebuilds what changed.
#   ./deploy/deploy.sh            # deploy the current checkout
#   ./deploy/deploy.sh --seed     # also add starter content (first deploy)
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -f .env.staging ]; then
  echo "Missing deploy/.env.staging. Copy .env.staging.example and fill it in." >&2
  exit 1
fi
for key in SITE_ADDRESS STAGING_USER STAGING_PASSWORD_HASH POSTGRES_PASSWORD JWT_SECRET EVIDENCE_SIGNING_KEY; do
  value=$(grep -E "^${key}=" .env.staging | cut -d= -f2-)
  if [ -z "$value" ]; then echo "deploy/.env.staging: $key is empty" >&2; exit 1; fi
done
if [ "$(grep -E '^JWT_SECRET=' .env.staging | cut -d= -f2- | wc -c)" -lt 33 ]; then
  echo "deploy/.env.staging: JWT_SECRET must be at least 32 characters" >&2; exit 1
fi

compose() { docker compose --env-file .env.staging -f docker-compose.staging.yml "$@"; }

echo "== Backup before deploy (if a database exists)"
if [ -n "$(compose ps -q db 2>/dev/null)" ]; then
  ./backup.sh
fi

echo "== Build and start"
compose up -d --build --remove-orphans   # the api container runs database migrations on start

echo "== Wait for the API"
for _ in $(seq 1 60); do
  if compose exec -T api python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/health', timeout=3)" 2>/dev/null; then
    break
  fi
  sleep 2
done
compose exec -T api python -c "import urllib.request; print(urllib.request.urlopen('http://localhost:8000/api/health', timeout=3).read().decode())"

if [ "${1:-}" = "--seed" ]; then
  echo "== Starter content (no demo users outside dev)"
  compose exec -T api python -m app.seed
fi

echo "== Done: https://$(grep -E '^SITE_ADDRESS=' .env.staging | cut -d= -f2-)"
