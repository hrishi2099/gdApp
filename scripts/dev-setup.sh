#!/usr/bin/env bash
# One-time local setup: install Postgres+PostGIS and Redis natively (Debian/Ubuntu),
# then create the dev role, database, and PostGIS extension. Requires sudo.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [ ! -f .env.dev ]; then
  cp .env.dev.example .env.dev
  echo "Created .env.dev from template."
fi
set -a; source .env.dev; set +a

echo "==> Installing PostgreSQL, PostGIS, Redis (sudo required)…"
sudo apt-get update
sudo apt-get install -y postgresql postgis redis-server

echo "==> Ensuring services are running…"
sudo systemctl enable --now postgresql redis-server || true

echo "==> Creating role / database / PostGIS extension…"
sudo -u postgres psql -tc "SELECT 1 FROM pg_roles WHERE rolname='${POSTGRES_USER}'" | grep -q 1 \
  || sudo -u postgres psql -c "CREATE ROLE ${POSTGRES_USER} LOGIN PASSWORD '${POSTGRES_PASSWORD}';"
sudo -u postgres psql -tc "SELECT 1 FROM pg_database WHERE datname='${POSTGRES_DB}'" | grep -q 1 \
  || sudo -u postgres createdb -O "${POSTGRES_USER}" "${POSTGRES_DB}"
sudo -u postgres psql -d "${POSTGRES_DB}" -c "CREATE EXTENSION IF NOT EXISTS postgis;"

echo ""
echo "==> Ready. Postgres on localhost:${POSTGRES_PORT}, Redis at ${REDIS_URL}"
echo "    Now run, in separate terminals:"
echo "      make backend      # FastAPI on :8000 (runs migrations first)"
echo "      make worker       # Celery worker (image processing)"
echo "      make beat         # Celery scheduler"
echo "      make frontend     # Next.js dev server on :3000"
