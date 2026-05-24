#!/usr/bin/env bash
# Run the FastAPI backend natively (with auto-reload). Creates the venv and runs
# migrations on first start.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
[ -f .env.dev ] || { echo "Run 'make setup' first (creates .env.dev)."; exit 1; }
set -a; source .env.dev; set +a
export THUMBNAIL_DIR="$ROOT/.thumbnails"
mkdir -p "$THUMBNAIL_DIR"

cd backend
[ -d .venv ] || python3 -m venv .venv
# shellcheck disable=SC1091
source .venv/bin/activate
pip install -q -r requirements.txt
alembic upgrade head
exec uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
