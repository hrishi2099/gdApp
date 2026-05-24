# gdApp — Project Context & Handoff

> **Purpose of this file:** a complete, self-contained snapshot so anyone (or a future
> AI session) can resume work without re-deriving the project. Last updated **2026-05-23**.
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

## 2. Current status (as of 2026-05-23)

**Working & verified MVP**, running locally on this machine. Built in order:
1. Architecture doc + full MVP (backend, frontend, DB, Docker, reverse proxy).
2. No-Docker local dev path (Makefile + scripts + `.env.dev`).
3. **Bug fix**: auth endpoints were 500-ing (see §8). Fixed and verified.
4. UX feature bundle: **before/after slider**, **per-plot history timeline**,
   **edit boundary (redraw)**, **GeoJSON boundary import**.

**Verification done this session:**
- Backend imports cleanly (`import app.main` → 23 routes); `compileall` clean.
- Alembic migration renders valid SQL offline (PostGIS extension, tables, GiST indexes).
- Frontend `tsc --noEmit` clean; `next build` succeeds (standalone output).
- Auth flow tested live via curl: register → 201, login → 200, wrong password → 401.
- Geodesic area helper sanity-checked (~1.24 km² for a 0.01° box).

**NOT yet done / unverified:**
- Never run a **real Sentinel-2 detection end-to-end** (no confirmed change event from real
  imagery). The worker code is correct but the actual STAC fetch + COG read + NDVI run on a
  real plot hasn't been observed producing an event.
- No automated test suite.
- Docker Compose stack not booted end-to-end (only native dev was run).

---

## 3. Tech stack

| Layer | Tech | Notes |
|---|---|---|
| Frontend | Next.js **14.2.35** (App Router, TS) + **MapLibre GL** 4.7 | 14.2.35 = latest 14.x (clears critical npm advisory). MapLibre loaded via dynamic import, `ssr:false`. |
| API | Python **3.12** + **FastAPI** 0.115 | `gunicorn`+uvicorn workers in prod, `uvicorn --reload` in dev. |
| Async | **Celery** 5.4 + **Redis** 7 | `worker` runs detection; `beat` schedules scans. |
| DB | **PostgreSQL 16 + PostGIS 3.4** | SQLAlchemy 2.0 + GeoAlchemy2 + Alembic. |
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

### Native (no Docker) — currently in use on this machine
```bash
make setup     # ONE TIME: apt-installs Postgres+PostGIS & Redis, creates DB, writes .env.dev
make backend   # FastAPI on :8000 (creates venv at backend/.venv, runs migrations)
make worker    # Celery worker
make beat      # Celery scheduler
make frontend  # Next dev server on :3000  ->  http://localhost:3000
```
Config: **`.env.dev`** (localhost hosts). Scripts in `scripts/` source it and force an
absolute `THUMBNAIL_DIR` so backend+worker share thumbnails.

### Docker
```bash
cp .env.example .env   # set JWT_SECRET, POSTGRES_PASSWORD, DOMAIN, CORS_ORIGINS
docker compose up --build -d   # https://localhost (or your DOMAIN)
```

### First use (either path)
Open the frontend → **Register → "Create your organization"** (first user = org **admin**;
registration auto-logs you in). Then draw or import a plot.

---

## 6. Current environment state (this machine)

- Native **Postgres (:5432)**, **Redis (:6379)**, **backend (:8000)**, **frontend (:3000)** were
  all running. Backend via `backend/.venv` with `uvicorn --reload`; worker + beat via Celery.
- `.env.dev` exists (POSTGRES_USER=`gdapp`, password `devpass`, db `gdapp`).
- **Database has 0 users** — it's clean. Diagnostic test accounts were created then deleted.
  Register a real account to start.
- `backend/.venv` exists with full requirements installed (incl. rasterio/pystac/alembic).
- `frontend/node_modules` installed; a production `.next` build exists from verification.
- ⚠️ Running `npm run build` while `next dev` is live can momentarily confuse the dev server's
  `.next`; if the dev UI looks off, restart `make frontend`.

> **Bash note for future sessions:** the shell tool's working directory **persists** between
> commands. Several commands above assume project root — `cd /home/winterwolf/newProject/gdApp`
> first, or use absolute paths. `.env.dev` is at repo root, not in `backend/`.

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

- **No real-imagery E2E run yet** (see §2).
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

```bash
# is the stack up?
ss -ltn | grep -E ':8000|:3000|:5432|:6379'
curl -s http://localhost:8000/api/health

# register + login smoke test
curl -s -X POST http://localhost:8000/api/auth/register -H 'Content-Type: application/json' \
  -d '{"organization_name":"Test","email":"you@example.com","password":"testpass123","full_name":"You"}'
curl -s -X POST http://localhost:8000/api/auth/login -H 'Content-Type: application/json' \
  -d '{"email":"you@example.com","password":"testpass123"}'

# count users (from repo root)
set -a && . ./.env.dev && set +a && cd backend && . .venv/bin/activate && python -c \
 "from sqlalchemy import select,func; from app.database import SessionLocal; from app.models import User; \
  db=SessionLocal(); print('users:', db.scalar(select(func.count()).select_from(User)))"

# backend logs are in the terminal running `make backend`; worker logs in `make worker`
```

---

## 16. Quick "resume work" checklist

1. `cd /home/winterwolf/newProject/gdApp`, read this file + `ARCHITECTURE.md`.
2. Start services (`make backend` / `worker` / `beat` / `frontend`) if not running.
3. Register a fresh org/user in the UI.
4. Draw or import a plot; click **Analyze now**; watch `make worker` logs.
5. Pick the next feature from §14 (recommended: notifications + cloud masking).
