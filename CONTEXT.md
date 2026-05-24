# gdApp — Project Context & Handoff

> **Purpose of this file:** a complete, self-contained snapshot so anyone (or a future
> AI session) can resume work without re-deriving the project. Last updated **2026-05-24**.
> For the formal design see [ARCHITECTURE.md](./ARCHITECTURE.md); for running it see
> [README.md](./README.md). This file is the "what/why/where we are" overview.

---

## 1. What this project is

**gdApp** monitors client-defined land plots for **new ground disturbance** (new roads,
excavation, land clearing, vegetation loss) using **free Sentinel-2 satellite imagery** and
**NDVI change detection**. A client draws a plot (polygon) on a map; the system periodically
pulls fresh imagery, compares it to a baseline, and raises reviewable **change events** with
before/after/diff thumbnails.

It is **client work** — built for an external client who wants automated monitoring and to be
*notified* when disturbance appears on their land.

### Critical constraint (do not forget)
The client originally mentioned detecting **potholes**. **Sub-meter objects (potholes, cracks)
are NOT detectable from affordable satellites** — they're smaller than a Sentinel-2 pixel
(~10 m). This was discussed and the client/user accepted the **free Sentinel-2 / large-change**
path. Pothole-scale work would require drones or street imagery (a different pipeline). The
imagery layer is kept **pluggable** so a commercial sub-meter provider could be added later.

---

## 2. Current status (as of 2026-05-24)

**Working & verified MVP**, running natively on Windows 11 (no Docker). Built in order:
1. Architecture doc + full MVP (backend, frontend, DB, Docker, reverse proxy).
2. No-Docker local dev path (Makefile + scripts + `.env.dev`).
3. **Bug fix**: auth endpoints were 500-ing (see §8). Fixed and verified.
4. UX feature bundle: **before/after slider**, **per-plot history timeline**,
   **edit boundary (redraw)**, **GeoJSON boundary import**.
5. **Sentinel-2 E2E verified** on real imagery (see below).

**Verified (2026-05-23):**
- Backend imports cleanly (`import app.main` → 23 routes); `compileall` clean.
- Alembic migration renders valid SQL offline (PostGIS extension, tables, GiST indexes).
- Frontend `tsc --noEmit` clean; `next build` succeeds (standalone output).
- Auth flow tested live via curl: register → 201, login → 200, wrong password → 401.
- Geodesic area helper sanity-checked (~1.24 km² for a 0.01° box).

**Verified (2026-05-24):**
- Real Sentinel-2 E2E run confirmed: STAC search → COG reads → NDVI diff → ChangeEvent written
  to DB with thumbnails. Test plot: Rondônia, Brazil (-63.05,-10.50,-62.90,-10.35),
  baseline 2021-07-04 → current 2026-04-24, 13.6 km² change detected, score=0.075.
- `backend/scripts/test_sentinel.py` is the standalone verification script (no DB/Celery needed).
- Two Windows-specific bugs found and fixed (see §8 items 7 and 8).

**Still not done:**
- No automated test suite.
- Docker Compose stack not booted end-to-end (only native Windows dev has been run).

---

## 3. Tech stack

| Layer | Tech | Notes |
|---|---|---|
| Frontend | Next.js **14.2.35** (App Router, TS) + **MapLibre GL** 4.7 | 14.2.35 = latest 14.x (clears critical npm advisory). MapLibre loaded via dynamic import, `ssr:false`. |
| API | Python **3.12** + **FastAPI** 0.115 | `gunicorn`+uvicorn workers in prod, `uvicorn --reload` in dev. |
| Async | **Celery** 5.4 + **Redis** 7 | `worker` runs detection; `beat` schedules scans. |
| DB | **PostgreSQL 18 + PostGIS 3.6** (local dev); Docker target is PG16+PostGIS3.4 | SQLAlchemy 2.0 + GeoAlchemy2 + Alembic. |
| Imagery | Sentinel-2 L2A COGs via **Earth Search STAC** (AWS Open Data) | `rasterio`/GDAL windowed reads; `pystac-client`. No API key needed. |
| Auth | Argon2id (passlib) + JWT (PyJWT) | access + refresh tokens. |
| Rate limit | **slowapi** (Redis-backed) | see §8 gotcha. |
| Proxy/TLS | **Caddy** 2 | automatic HTTPS. |
| Deploy | Docker Compose **or** native+systemd | target is a **Hostinger VPS**. |

---

## 4. Repository map

```
gdApp/
├── ARCHITECTURE.md            # full design doc (components, pipeline, security, topology)
├── README.md                  # setup & deploy (Docker + native)
├── CONTEXT.md                 # THIS FILE
├── docker-compose.yml         # db, redis, backend, worker, beat, frontend, caddy
├── Caddyfile                  # reverse proxy + auto-TLS; /api/* -> backend, else -> frontend
├── Makefile                   # native dev: make setup/backend/worker/beat/frontend
├── .env.example               # Docker env template
├── .env.dev.example           # native (localhost) env template -> copied to .env.dev
├── scripts/                   # native dev scripts (dev-setup, backend, worker, beat, frontend)
│
├── backend/
│   ├── Dockerfile             # python:3.12-slim; GDAL env tuned for remote COG reads
│   ├── requirements.txt
│   ├── alembic.ini
│   └── app/
│       ├── main.py            # FastAPI factory: CORS, security headers, slowapi wiring
│       ├── config.py          # pydantic-settings (reads env vars / .env)
│       ├── database.py        # engine, SessionLocal, Base, get_db
│       ├── models/            # Organization, User(+UserRole), Plot, ChangeEvent(+EventStatus), AuditLog
│       ├── schemas/           # Pydantic request/response (auth, user, plot, change_event)
│       ├── api/               # routers: auth, users, plots, change_events, health (+ __init__ aggregator)
│       ├── core/              # security (jwt/argon2), deps (auth+RBAC), audit, ratelimit
│       ├── services/          # geo (GeoJSON<->PostGIS, area), imagery (STAC+COG), detection (NDVI)
│       ├── workers/           # celery_app, tasks (analyze_plot, scan_due_plots)
│       └── alembic/versions/0001_initial.py
│   └── scripts/
│       └── test_sentinel.py   # standalone Sentinel-2 E2E test (no DB/Celery needed)
│
└── frontend/
    ├── Dockerfile             # multi-stage, Next standalone output
    ├── package.json
    └── src/
        ├── app/               # layout, page (redirect), login, register, dashboard/(layout,page)
        ├── components/        # MapView, BeforeAfterSlider, PlotHistory, EventDetail, AuthImage
        └── lib/               # api (fetch wrapper + token refresh), auth (context), types
```

---

## 5. How to run

### Native on Windows (current setup — no Docker)

Prerequisites already installed on this machine:
- PostgreSQL 18 + PostGIS 3.6 (service: `postgresql-x64-18`, running on :5432)
- Memurai (Redis-compatible, running on :6379)
- Python 3.12 at `C:\Python312\python.exe`
- Node 24 / npm 11

Run each process in a separate CMD window:

**CMD 1 — Backend**
```cmd
cd C:\Users\hrish\Documents\gdApp\backend
.venv\Scripts\activate
set POSTGRES_USER=gdapp& set POSTGRES_PASSWORD=devpass& set POSTGRES_DB=gdapp& set POSTGRES_HOST=localhost& set POSTGRES_PORT=5432
set REDIS_URL=redis://localhost:6379/0& set JWT_SECRET=dev-only-secret& set CORS_ORIGINS=http://localhost:3000
set THUMBNAIL_DIR=C:\Users\hrish\Documents\gdApp\.thumbnails& set ACCESS_TOKEN_EXPIRE_MINUTES=30& set REFRESH_TOKEN_EXPIRE_DAYS=14
set PROJ_DATA=C:\Users\hrish\Documents\gdApp\backend\.venv\Lib\site-packages\rasterio\proj_data
set PROJ_LIB=%PROJ_DATA%
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

**CMD 2 — Celery worker** (use `--pool=solo` on Windows — see §8 item 8)
```cmd
cd C:\Users\hrish\Documents\gdApp\backend
.venv\Scripts\activate
set POSTGRES_USER=gdapp& set POSTGRES_PASSWORD=devpass& set POSTGRES_DB=gdapp& set POSTGRES_HOST=localhost& set POSTGRES_PORT=5432
set REDIS_URL=redis://localhost:6379/0& set JWT_SECRET=dev-only-secret
set THUMBNAIL_DIR=C:\Users\hrish\Documents\gdApp\.thumbnails
set PROJ_DATA=C:\Users\hrish\Documents\gdApp\backend\.venv\Lib\site-packages\rasterio\proj_data
set PROJ_LIB=%PROJ_DATA%
celery -A app.workers.celery_app.celery worker --loglevel=info --concurrency=1 --pool=solo
```

**CMD 3 — Celery beat**
```cmd
cd C:\Users\hrish\Documents\gdApp\backend
.venv\Scripts\activate
set POSTGRES_USER=gdapp& set POSTGRES_PASSWORD=devpass& set POSTGRES_DB=gdapp& set POSTGRES_HOST=localhost& set POSTGRES_PORT=5432
set REDIS_URL=redis://localhost:6379/0& set JWT_SECRET=dev-only-secret
celery -A app.workers.celery_app.celery beat --loglevel=info
```

**CMD 4 — Frontend**
```cmd
cd C:\Users\hrish\Documents\gdApp\frontend
set NEXT_PUBLIC_API_BASE=http://localhost:8000/api
npm run dev
```

Open **http://localhost:3000**. API docs at **http://localhost:8000/api/docs**.

### Docker (untested end-to-end, target: Hostinger VPS)
```bash
cp .env.example .env   # set JWT_SECRET, POSTGRES_PASSWORD, DOMAIN, CORS_ORIGINS
docker compose up --build -d   # https://localhost (or your DOMAIN)
```

### First use (either path)
Open the frontend → **Register → "Create your organization"** (first user = org **admin**;
registration auto-logs you in). Then draw or import a plot.

---

## 6. Current environment state (this machine)

**Machine:** Windows 11 Pro, `C:\Users\hrish\Documents\gdApp`

- **PostgreSQL 18** service `postgresql-x64-18` running on :5432. DB: `gdapp`, user: `gdapp`, password: `devpass`. Postgres superuser password: `root`.
- **Memurai** (Redis-compatible) running on :6379. No auth.
- **PostGIS 3.6** installed on the `gdapp` database.
- `backend/.venv` exists — Python 3.12, full requirements installed (rasterio, pystac, alembic, etc.).
- `frontend/node_modules` installed.
- `.env.dev` exists at repo root with all required vars including `PROJ_DATA`/`PROJ_LIB` (Windows PROJ fix).
- **Database has test users** from E2E verification (`test@example.com`, `test2@example.com`). Clear them or register a fresh org to start clean.
- ⚠️ Running `npm run build` while `next dev` is live can momentarily confuse the dev server's `.next`; restart `npm run dev` if the UI looks broken.

> **Path note for future sessions:** project root is `C:\Users\hrish\Documents\gdApp`. `.env.dev` is at repo root, not in `backend/`. Use CMD or PowerShell — the bash scripts assume Linux and will fail on Windows (WSL has no full distro installed).

---

## 7. Key decisions & rationale

- **Sentinel-2 (free)** over commercial: cost + the physics of 10 m pixels. Detects large
  change only. (See §1 constraint.)
- **Python/FastAPI** backend: best geospatial/ML ecosystem (rasterio, GDAL, shapely).
- **PostGIS**: first-class geometry storage + spatial indexes; this is why SQLite/Prisma were
  rejected (user asked about Prisma — it's a Node ORM with no real PostGIS support and doesn't
  fit a Python backend).
- **Self-hosted Docker on Hostinger VPS** (cloud-agnostic); native+systemd is the no-container
  alternative.
- **NDVI differencing** as the v1 detector: robust, explainable, cheap. Behind a seam so an ML
  model can replace it.
- **Windowed COG reads** (not full-scene downloads): keeps it light enough for a cheap VPS.

---

## 8. Bugs fixed & gotchas (read before debugging)

1. **slowapi 500 on auth (FIXED).** With `headers_enabled=True`, slowapi tries to inject
   rate-limit headers; if the endpoint returns a Pydantic model (not a `Response`) and has no
   `response` param, it raises `parameter 'response' must be an instance of ...Response` →
   every register/login/refresh 500'd. **Fix:** declared `response: Response` param on the three
   rate-limited endpoints in `backend/app/api/auth.py`. Symptom was misleading: login to a
   non-existent user returns a correct `401 Invalid credentials` (that path dodges the bug),
   which is the "invalid credentials" the user reported — the real cause was registration
   crashing so no user ever existed.
2. **Thumbnail URL double-prefix (FIXED).** Backend returns thumbnail paths **without** `/api`
   (e.g. `/change-events/{id}/thumbnail/before`) because the frontend API client prepends
   `NEXT_PUBLIC_API_BASE` (`/api`).
3. **Thumbnails are auth-protected**, so `<img src>` can't load them directly. Frontend fetches
   them as blobs with the bearer token → object URLs (`AuthImage`, `BeforeAfterSlider`).
4. **Alembic + GeoAlchemy2:** geometry columns use `spatial_index=False` in the migration and
   GiST indexes are created explicitly (`postgresql_using="gist"`) to avoid double-index issues.
   The initial migration also runs `CREATE EXTENSION IF NOT EXISTS postgis`.
5. **GDAL env for remote COGs** is set in `backend/Dockerfile`
   (`GDAL_DISABLE_READDIR_ON_OPEN=EMPTY_DIR`, `CPL_VSIL_CURL_ALLOWED_EXTENSIONS=.tif`, etc.).
   Native dev relies on rasterio's bundled GDAL.
6. **Next.js advisories:** pinned 14.2.35. Remaining `npm audit` items need Next 15/16 (major)
   and concern features we don't use (next/image optimizer, middleware, i18n, rewrites).
7. **PROJ database conflict on Windows (FIXED).** PostGIS ships an old `proj.db` (layout version 2)
   in `C:\Program Files\PostgreSQL\18\share\contrib\postgis-3.6\proj\`. Rasterio expects version ≥ 4.
   When rasterio imports GDAL/PROJ it picks up the PostGIS path first and crashes with
   `CRSError: The EPSG code is unknown`. **Fix:** set `PROJ_DATA` and `PROJ_LIB` to rasterio's
   bundled proj data (`backend/.venv/Lib/site-packages/rasterio/proj_data`) before importing
   rasterio. Applied in `.env.dev` and guarded in `app/services/imagery.py` (`os.environ.setdefault`).
   No-op on Linux/Docker where PostGIS's PROJ is not on the path.
8. **Celery prefork pool fails on Windows (FIXED).** Celery's default `prefork` pool uses
   shared memory semaphores that Windows denies (`PermissionError: [WinError 5]`). **Fix:**
   use `--pool=solo --concurrency=1` on Windows. Applied in `scripts/worker.sh` via OS detection.
   Production (Linux/Docker) continues to use prefork with concurrency=2.

---

## 9. Detection pipeline (how a change event is born)

In the Celery **worker** (`backend/app/workers/tasks.py` → `analyze_plot`):
1. Read plot bbox from PostGIS geometry.
2. STAC search Earth Search for Sentinel-2 L2A scenes over the bbox, from `baseline_date` (or
   `today - BASELINE_LOOKBACK_DAYS`) to today, cloud `< MAX_CLOUD_COVER`.
3. baseline = earliest scene, current = newest scene (skip if same/none-new).
4. `run_detection` (`services/detection.py`): windowed-read RED(B04)+NIR(B08) for both scenes,
   `ΔNDVI = NDVI(current) − NDVI(baseline)`, flag pixels where `ΔNDVI < −NDVI_CHANGE_THRESHOLD`.
5. If disturbed area `≥ MIN_CHANGE_AREA_M2`: vectorize mask → MultiPolygon (reprojected to 4326),
   compute area + score, render before/after (from `visual` asset) + diff PNG thumbnails.
6. Persist `ChangeEvent`, update `plot.last_checked_at`, call `_notify` (currently just a log).

`beat` runs `scan_due_plots` every `SCAN_INTERVAL_MINUTES`, enqueueing `analyze_plot` for each
monitored plot not checked within the interval. Creating a plot or hitting **Analyze now** also
enqueues immediately.

**Tuning knobs** (env): `NDVI_CHANGE_THRESHOLD` (0.25), `MIN_CHANGE_AREA_M2` (500),
`MAX_CLOUD_COVER` (20), `SCAN_INTERVAL_MINUTES` (360), `BASELINE_LOOKBACK_DAYS` (365).

---

## 10. Data model

- **organizations** (tenant): id, name, created_at.
- **users**: id, organization_id, email (unique, lowercased), hashed_password, full_name,
  role (`admin`|`analyst`|`viewer`), is_active, created_at.
- **plots**: id, organization_id, created_by, name, description, **geom** (Polygon, 4326),
  monitoring_enabled, baseline_date, last_checked_at, created_at.
- **change_events**: id, organization_id, plot_id, **geom** (MultiPolygon, 4326, nullable),
  detected_at, baseline/current_scene_date, change_score, area_changed_m2,
  status (`new`|`reviewed`|`dismissed`), before/after/diff_thumb (filenames), reviewed_by/at.
- **audit_logs**: append-only (actor, action, target, ip, detail, created_at).

Multi-tenancy: every query is scoped to the caller's `organization_id`.

---

## 11. API surface (prefix `/api`)

- `POST /auth/register` · `POST /auth/login` · `POST /auth/refresh` · `GET /auth/me`
  (register/login/refresh are rate-limited)
- `GET/POST /users` · `PATCH /users/{id}/role` · `PATCH /users/{id}/active` (admin only)
- `GET/POST /plots` · `GET/PATCH/DELETE /plots/{id}` · `POST /plots/{id}/analyze`
  (write/delete/analyze require analyst+; `PATCH` accepts `geometry` to replace the boundary)
- `GET /change-events` (filters: `plot_id`, `status`, `limit`, `offset`) · `GET /change-events/{id}`
  · `PATCH /change-events/{id}/status` (analyst+) · `GET /change-events/{id}/thumbnail/{before|after|diff}`
- `GET /health` · `GET /health/db` · docs at `/api/docs`

Roles: **admin** (manage org+users), **analyst** (manage plots, review events), **viewer** (read-only).

---

## 12. Security model (summary)

HTTPS via Caddy (HSTS); Argon2id hashing; short-lived JWT access + refresh; RBAC via FastAPI
deps; per-tenant isolation on every query; Pydantic validation + geometry size/vertex guards
(`services/geo.py`: max 2000 vertices, max 2000 km²); strict CORS allow-list; security headers
middleware; Redis-backed rate limiting on auth; append-only audit log; non-root containers;
internal services (db/redis) not exposed to host.

---

## 13. Known limitations / caveats

- **Potholes/sub-meter not feasible** with Sentinel-2 (see §1).
- **Edit boundary = redraw-to-replace**, not vertex dragging.
- **Import = GeoJSON only** (Polygon/Feature/FeatureCollection/MultiPolygon→first ring). No
  KML/Shapefile yet (would need a parser dependency).
- **Notifications are a log line only** — no email/Slack/webhook yet.
- **Map base tiles = OpenStreetMap raster** (fine for dev; for production use a proper tile
  provider per OSM usage policy).
- **Per-plot detection settings** not yet configurable (global env only).
- **No password reset / email verification / user-invite** flows yet.

---

## 14. Feature backlog (suggested next, in priority order)

**Recommended next:** notifications + cloud masking.
- **Real notifications** — email (SMTP)/Slack/Telegram/webhook on change-event creation. This is
  the client's core ask ("the update needs to be reported"); currently just logged.
- **Per-plot config** — threshold, min area, scan frequency, baseline, alert recipients.
- **Cloud masking** via Sentinel-2 **SCL band** — skip clouds/shadows to cut false positives.
- **Multi-index detection** — add NDBI/BSI for new roads/buildings, not just vegetation loss.
- **Persistence check** — only alert if change appears in 2 consecutive scenes.
- **Self-service auth** — password reset, email verification, email user invites.
- **Audit-log viewer UI** (data already stored).
- **Bigger bets:** Sentinel-1 SAR (cloud-independent + subsidence), commercial high-res provider,
  ML change detector, 2FA, API keys, reports/export (PDF/CSV), KML/Shapefile import, true vertex
  editing.

**Already built (don't redo):** before/after slider, per-plot history timeline + sparkline,
edit boundary (redraw), GeoJSON import.

---

## 15. Handy diagnostics

```cmd
:: is the stack up? (CMD)
netstat -an | findstr ":8000 :3000 :5432 :6379"
curl -s http://localhost:8000/api/health

:: register + login smoke test
curl -s -X POST http://localhost:8000/api/auth/register -H "Content-Type: application/json" ^
  -d "{\"organization_name\":\"Test\",\"email\":\"you@example.com\",\"password\":\"testpass123\",\"full_name\":\"You\"}"
curl -s -X POST http://localhost:8000/api/auth/login -H "Content-Type: application/json" ^
  -d "{\"email\":\"you@example.com\",\"password\":\"testpass123\"}"

:: run standalone Sentinel-2 test (no DB/Celery needed)
cd C:\Users\hrish\Documents\gdApp\backend
set PROJ_DATA=C:\Users\hrish\Documents\gdApp\backend\.venv\Lib\site-packages\rasterio\proj_data
set PROJ_LIB=%PROJ_DATA%
.venv\Scripts\python scripts\test_sentinel.py

:: run full detection task synchronously (needs DB running, no Celery broker)
cd C:\Users\hrish\Documents\gdApp\backend
set POSTGRES_USER=gdapp& set POSTGRES_PASSWORD=devpass& set POSTGRES_DB=gdapp& set POSTGRES_HOST=localhost& set POSTGRES_PORT=5432
set REDIS_URL=redis://localhost:6379/0& set JWT_SECRET=dev-only-secret
set THUMBNAIL_DIR=C:\Users\hrish\Documents\gdApp\.thumbnails
set PROJ_DATA=C:\Users\hrish\Documents\gdApp\backend\.venv\Lib\site-packages\rasterio\proj_data
.venv\Scripts\python -c "from app.workers.tasks import analyze_plot; print(analyze_plot.apply(args=['PLOT-UUID-HERE']).get())"
```

---

## 16. Quick "resume work" checklist

1. Read this file + `ARCHITECTURE.md`. Project root: `C:\Users\hrish\Documents\gdApp`.
2. Verify services are up: `netstat -an | findstr ":5432 :6379"` (PostgreSQL + Memurai must be running).
3. Start backend, worker, beat, frontend in 4 CMD windows (see §5).
4. Open http://localhost:3000. Register a fresh org/user (or use existing test accounts).
5. Draw or import a plot; click **Analyze now**; watch the worker CMD window for detection logs.
6. Pick the next feature from §14 (recommended: notifications + cloud masking).
