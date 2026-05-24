# gdApp — Ground Disturbance Monitoring

Monitor land plots for **new ground disturbance** (roads, excavation, clearing,
vegetation loss) using free **Sentinel-2** satellite imagery and NDVI change detection.

Draw a plot on a map, and the system periodically pulls fresh imagery, compares it to a
baseline, and raises reviewable **change events** with before / after / diff thumbnails.

> See [ARCHITECTURE.md](./ARCHITECTURE.md) for the full design, data model, and detection
> pipeline.

## Stack

| Layer | Tech |
|---|---|
| Frontend | Next.js 14 (App Router, TypeScript) + MapLibre GL |
| API | Python 3.12 + FastAPI |
| Async processing | Celery + Redis (worker + beat scheduler) |
| Database | PostgreSQL 16 + PostGIS 3.4 |
| Imagery | Sentinel-2 L2A COGs via Earth Search STAC (AWS Open Data) |
| Reverse proxy / TLS | Caddy (automatic HTTPS) |
| Orchestration | Docker Compose |

---

## Quick start (local)

Prerequisites: **Docker** + **Docker Compose**.

```bash
# 1. Configure environment
cp .env.example .env

# 2. Generate strong secrets and put them in .env
openssl rand -hex 48   # -> JWT_SECRET
openssl rand -hex 24   # -> POSTGRES_PASSWORD

# 3. Build & start everything
docker compose up --build -d

# 4. Open the app (Caddy serves HTTPS with a local CA for DOMAIN=localhost)
#    https://localhost  (accept the one-time self-signed warning)
```

Then in the UI:
1. **Create your organization** (first user becomes admin).
2. Click **“+ New plot”**, click on the map to drop corners, press **Finish**, name it, **Save**.
3. The plot is queued for analysis automatically. Click **“Analyze now”** to re-run on demand.
4. Detected disturbances appear under **Change events** — click one for before/after/diff.

> **Note on first results:** analysis compares the newest low-cloud scene to one ~1 year
> earlier (configurable). It needs at least two usable Sentinel-2 scenes over the AOI, and
> the plot must be larger than a few 10 m pixels. Cloudy areas may take a few revisit cycles.

---

## Deploy on a Hostinger VPS

1. Point a DNS **A record** (e.g. `gdapp.yourdomain.com`) at the VPS public IP.
2. Open firewall ports **80** and **443** (and keep 22 for SSH).
3. Install Docker + Docker Compose plugin on the VPS.
4. Copy this repo to the server, then:

   ```bash
   cp .env.example .env
   # Edit .env:
   #   DOMAIN=gdapp.yourdomain.com
   #   JWT_SECRET=<openssl rand -hex 48>
   #   POSTGRES_PASSWORD=<openssl rand -hex 24>
   #   CORS_ORIGINS=https://gdapp.yourdomain.com
   docker compose up --build -d
   ```

Caddy automatically obtains and renews a Let's Encrypt certificate for `DOMAIN`.

Useful ops:
```bash
docker compose ps                 # service status
docker compose logs -f worker     # detection job logs
docker compose logs -f backend    # API logs
docker compose down               # stop (volumes/data preserved)
```

Data lives in named Docker volumes: `db_data` (Postgres), `thumbs` (thumbnails),
`redis_data`, `caddy_data`. Back these up.

---

## Configuration (.env)

| Variable | Purpose |
|---|---|
| `DOMAIN` | Public hostname Caddy serves (use `localhost` for local). |
| `JWT_SECRET` | Signing key for access/refresh tokens. **Must be strong.** |
| `POSTGRES_PASSWORD` | Database password. |
| `CORS_ORIGINS` | Comma-separated allowed browser origins. |
| `MAX_CLOUD_COVER` | Max scene cloud-cover % to consider (default 20). |
| `NDVI_CHANGE_THRESHOLD` | NDVI drop to count a pixel as disturbed (default 0.25). |
| `MIN_CHANGE_AREA_M2` | Minimum disturbed area to raise an event (default 500 m²). |
| `SCAN_INTERVAL_MINUTES` | How often the scheduler re-checks each plot (default 360). |
| `BASELINE_LOOKBACK_DAYS` | How far back to look for a baseline scene (default 365). |

Tune `NDVI_CHANGE_THRESHOLD` / `MIN_CHANGE_AREA_M2` to trade sensitivity vs false positives.

---

## Roles & security

- Roles: **admin** (manage org + users), **analyst** (manage plots, review events),
  **viewer** (read-only).
- Argon2id password hashing; short-lived JWT access tokens + refresh tokens.
- Every query is scoped to the caller's organization (multi-tenant isolation).
- Rate limiting on auth endpoints (Redis-backed), strict CORS, security headers, request
  validation, geometry size limits, append-only audit log, non-root containers, internal
  services not exposed to the host.

### Dependency advisories

The frontend pins **Next.js 14.2.35** (latest 14.x; clears the known critical advisory).
Some remaining `npm audit` items are only fixed in Next 15/16 (a major upgrade) and concern
features this app does **not** use (next/image optimizer, middleware, i18n, rewrites). A
future Next 15 migration is recommended; until then the unused surfaces are not exposed.

---

## Local development (no Docker)

The only hard dependency is **PostgreSQL + PostGIS** (the app uses spatial types) plus
**Redis**. A `Makefile` wraps the whole flow. On Debian/Ubuntu:

```bash
make setup        # installs Postgres+PostGIS & Redis (sudo), creates the dev DB,
                  # and writes .env.dev from the template. Run once.
```

Then run each process in its own terminal:

```bash
make backend      # FastAPI on :8000 — creates the venv & runs migrations on first start
make worker       # Celery worker (imagery download + change detection)
make beat         # Celery scheduler (periodic plot scans)
make frontend     # Next.js dev server on :3000  ->  open http://localhost:3000
```

Config for native dev lives in **`.env.dev`** (copied from `.env.dev.example`), which points
at `localhost` instead of Docker service names. The run scripts live in `scripts/`.

> Not on Debian/Ubuntu? Install `postgresql`, the matching `postgis` package, and `redis`
> with your OS package manager, create a `gdapp` role + database, run
> `CREATE EXTENSION postgis;`, then `cp .env.dev.example .env.dev` and use the `make` targets.

> Manual equivalent (no Make): source `.env.dev`, then in `backend/` create a venv,
> `pip install -r requirements.txt`, `alembic upgrade head`, `uvicorn app.main:app --reload`,
> and run the two `celery` commands; in `frontend/` run
> `NEXT_PUBLIC_API_BASE=http://localhost:8000/api npm run dev`.

API docs (when running): `http://localhost:8000/api/docs`.

---

## How detection works (short version)

For each monitored plot the worker:
1. searches Earth Search for low-cloud Sentinel-2 L2A scenes over the plot bbox,
2. windowed-reads only the AOI from the remote COGs (no full-scene downloads),
3. computes `ΔNDVI = NDVI(current) − NDVI(baseline)`,
4. flags pixels with a strong NDVI drop, vectorizes them into a footprint,
5. if the disturbed area exceeds the threshold, stores a `ChangeEvent` + thumbnails.

The detector lives behind a `Detector`/`ImageryProvider` seam so an ML model or a
commercial high-resolution provider can be swapped in later without touching the API.
