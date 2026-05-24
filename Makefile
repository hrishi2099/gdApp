# Local development without Docker.
#   make setup      -> install Postgres+PostGIS & Redis, create the dev DB (run once)
#   make backend    -> FastAPI on :8000 (creates venv + runs migrations)
#   make worker     -> Celery worker
#   make beat       -> Celery scheduler
#   make frontend   -> Next.js dev server on :3000
# Run backend / worker / beat / frontend each in their own terminal.

.PHONY: setup backend worker beat frontend

setup:
	bash scripts/dev-setup.sh

backend:
	bash scripts/backend.sh

worker:
	bash scripts/worker.sh

beat:
	bash scripts/beat.sh

frontend:
	bash scripts/frontend.sh
