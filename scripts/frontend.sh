#!/usr/bin/env bash
# Run the Next.js dev server natively (talks to the API on :8000).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
if [ -f .env.dev ]; then
  set -a; source .env.dev; set +a
fi
export NEXT_PUBLIC_API_BASE="${NEXT_PUBLIC_API_BASE:-http://localhost:8000/api}"

cd frontend
[ -d node_modules ] || npm install
exec npm run dev
