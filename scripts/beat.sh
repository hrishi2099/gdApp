#!/usr/bin/env bash
# Run the Celery beat scheduler natively (periodically enqueues plot scans).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
[ -f .env.dev ] || { echo "Run 'make setup' first."; exit 1; }
set -a; source .env.dev; set +a

cd backend
[ -d .venv ] || { echo "Run 'make backend' once first to create the venv."; exit 1; }
# shellcheck disable=SC1091
source .venv/bin/activate
exec celery -A app.workers.celery_app.celery beat --loglevel=info
