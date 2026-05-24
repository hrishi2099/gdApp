#!/usr/bin/env bash
# Run the Celery worker natively (imagery download + change detection).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
[ -f .env.dev ] || { echo "Run 'make setup' first."; exit 1; }
set -a; source .env.dev; set +a
export THUMBNAIL_DIR="$ROOT/.thumbnails"
mkdir -p "$THUMBNAIL_DIR"

cd backend
[ -d .venv ] || { echo "Run 'make backend' once first to create the venv."; exit 1; }
# shellcheck disable=SC1091
source .venv/bin/activate
# Windows requires --pool=solo (prefork uses shared memory that Windows denies).
# On Linux/Docker the default prefork pool is used automatically.
if [[ "$OSTYPE" == "msys" || "$OSTYPE" == "cygwin" || "$OS" == "Windows_NT" ]]; then
  exec celery -A app.workers.celery_app.celery worker --loglevel=info --concurrency=1 --pool=solo
else
  exec celery -A app.workers.celery_app.celery worker --loglevel=info --concurrency=2
fi
