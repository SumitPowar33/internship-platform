#!/usr/bin/env bash
# Runs every test suite and prints one PASS/FAIL line per suite.
# Coverage gates: never lower them; raise when coverage rises 2 points.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BACKEND_COV_GATE=95
FAIL=0

echo "== Backend (pytest) =="
cd "$ROOT/backend"
if [ -d "$ROOT/.venv" ]; then . "$ROOT/.venv/bin/activate"; fi
export ENV=test
export JWT_SECRET="${TEST_JWT_SECRET:-test-only-jwt-secret-not-used-anywhere-else-000}"
export DATABASE_URL="${TEST_DATABASE_URL:-postgresql+psycopg://intern:intern_dev_pw@localhost:5432/internship_test}"
if python -m pytest -q --cov=app --cov-report=term-missing:skip-covered --cov-fail-under=$BACKEND_COV_GATE; then
  echo "PASS backend"
else
  echo "FAIL backend"; FAIL=1
fi

if [ -f "$ROOT/frontend/package.json" ]; then
  echo "== Frontend (build + tests) =="
  cd "$ROOT/frontend"
  if npm run --silent build && npm test --silent; then echo "PASS frontend"; else echo "FAIL frontend"; FAIL=1; fi
fi

exit $FAIL
