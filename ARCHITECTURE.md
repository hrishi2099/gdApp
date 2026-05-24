# gdApp — Architecture

Satellite-based **ground-disturbance monitoring** platform. Clients define land plots
(Areas of Interest). The system periodically pulls fresh Sentinel-2 satellite imagery,
compares it against a baseline, and detects significant ground changes (new roads,
excavation, clearing, vegetation loss). Detected changes become reviewable, alertable
**change events**.

---

## 1. Scope & constraints

| Decision | Choice | Rationale |
|---|---|---|
| Imagery | **Sentinel-2 L2A** (free, ESA Copernicus, ~10 m) | Free, 5-day revisit, global. Sufficient for *large* changes. |
| Detection target | Roads, excavation, clearing, vegetation loss (>10 m) | Pixel size is ~10 m; sub-meter objects (potholes) are **not** detectable from this imagery. |
| Backend | Python 3.12 + FastAPI + Celery | Best geospatial/ML ecosystem (rasterio, GDAL, shapely, numpy). |
| Frontend | Next.js 14 (App Router) + MapLibre GL | Modern React; MapLibre is open-source, no token required. |
| Database | PostgreSQL 16 + PostGIS 3.4 (Docker target); PG18 + PostGIS 3.6 verified in native dev | First-class geometry storage & spatial queries. |
| Async | Celery + Redis | Imagery processing is slow & I/O heavy → offload from API. |
| Deployment | Docker Compose on a Hostinger VPS | Self-hosted, cloud-agnostic, cheap. Caddy reverse proxy = automatic HTTPS. |

> **Pluggability:** the imagery layer is an interface (`ImageryProvider`). Sentinel-2 is the
> default implementation; a commercial sub-meter provider (Planet/Airbus) can be dropped in
> later without touching the detection or API layers.

> **Verified 2026-05-24:** the full Sentinel-2 pipeline (STAC search → windowed COG reads →
> NDVI differencing → ChangeEvent DB write + thumbnails) has been run end-to-end on real
> imagery. Test location: Rondônia, Brazil. Result: 13.6 km² change detected, score=0.075.

---

## 2. Component overview

```
                          ┌────────────────────────────────────────────┐
                          │                Hostinger VPS                 │
                          │                                              │
   Browser  ── HTTPS ─►   │  ┌────────┐   reverse proxy (auto-TLS)       │
                          │  │  Caddy  │                                  │
                          │  └───┬────┘                                  │
                          │      │  /api/*            /  (everything else)│
                          │      ▼                    ▼                   │
                          │  ┌─────────┐         ┌──────────┐            │
                          │  │ FastAPI │         │ Next.js  │            │
                          │  │  (API)  │         │ frontend │            │
                          │  └────┬────┘         └──────────┘            │
                          │       │                                       │
                          │   ┌───┴───────────────┐                      │
                          │   ▼                   ▼                      │
                          │ ┌──────────────┐  ┌───────┐                  │
                          │ │ PostgreSQL   │  │ Redis │ ◄── broker/result│
                          │ │  + PostGIS   │  └───┬───┘                  │
                          │ └──────────────┘      │                      │
                          │       ▲          ┌────┴─────┐                │
                          │       │          ▼          ▼                │
                          │       │     ┌─────────┐ ┌─────────┐          │
                          │       └─────┤ Celery  │ │ Celery  │          │
                          │             │ worker  │ │  beat   │          │
                          │             └────┬────┘ └─────────┘          │
                          │                  │ thumbnails (volume)       │
                          └──────────────────┼───────────────────────────┘
                                             │ HTTPS range reads (COG)
                                             ▼
                              Sentinel-2 L2A Cloud-Optimized GeoTIFFs
                              (AWS Open Data, via Earth Search STAC API)
```

### Services (docker-compose)
- **caddy** — TLS termination + reverse proxy. Routes `/api/*` → backend, everything else → frontend.
- **frontend** — Next.js server (SSR + static).
- **backend** — FastAPI (uvicorn/gunicorn). Stateless; horizontally scalable.
- **worker** — Celery worker: runs imagery download + change detection.
- **beat** — Celery beat: schedules periodic plot scans.
- **db** — PostgreSQL + PostGIS.
- **redis** — Celery broker + result backend + rate-limit store.

---

## 3. Data model

```
Organization (tenant)
  └── User (role: admin | analyst | viewer)
  └── Plot (name, geometry POLYGON, monitoring_enabled, baseline_date, last_checked_at)
        └── ChangeEvent (geometry, detected_at, scene dates, change_score,
                         area_changed_m2, status: new|reviewed|dismissed,
                         before_thumb, after_thumb, diff_thumb)
AuditLog (actor, action, target, ip, timestamp)   -- append-only
```

- **Multi-tenancy** is enforced at the query layer: every Plot/ChangeEvent belongs to an
  `organization_id`; all queries are filtered by the caller's org. A user can never read
  another tenant's data.
- Geometries are stored as PostGIS `geometry(Polygon, 4326)` (WGS84 lon/lat).

---

## 4. Change-detection pipeline

Runs in the Celery worker, per monitored plot:

1. **Search** — Query the Earth Search STAC API for Sentinel-2 L2A scenes intersecting the
   plot's bounding box, within a date window, sorted by lowest cloud cover.
2. **Select** — Pick a *baseline* scene (around `baseline_date`) and the newest *current*
   scene below the cloud-cover threshold. Skip if no new usable scene since `last_checked_at`.
3. **Read** — Using `rasterio`, do **windowed reads** of only the AOI window from the remote
   COG Red (B04) and NIR (B08) bands over HTTP range requests — no full-scene download.
4. **Compute** — NDVI = (NIR − Red) / (NIR + Red) for baseline and current.
   `ΔNDVI = current − baseline`. Strong negative ΔNDVI = vegetation/ground loss (the typical
   signature of new roads, excavation, clearing).
5. **Threshold & vectorize** — Mask pixels where `|ΔNDVI| > τ`, clean small specks, polygonize
   the disturbance regions, compute `area_changed_m2` and a normalized `change_score`.
6. **Persist** — If disturbance exceeds the per-plot minimum area, write a `ChangeEvent`
   (with before/after/diff PNG thumbnails) and emit a notification.
7. **Update** — Set `plot.last_checked_at`.

> NDVI differencing is the v1 detector — robust, explainable, cheap. The detector is behind a
> `Detector` interface so an ML model (e.g. a Siamese change-detection CNN) can replace it later.

---

## 5. Security model

- **Transport:** HTTPS everywhere (Caddy auto-provisions Let's Encrypt certs). HSTS enabled.
- **AuthN:** email + password (Argon2id hashing). Short-lived JWT **access** tokens +
  rotating **refresh** tokens. Tokens signed with a strong secret (`JWT_SECRET`).
- **AuthZ:** role-based — `admin` (manage org & users), `analyst` (manage plots, review
  events), `viewer` (read-only). Enforced via FastAPI dependencies.
- **Tenant isolation:** every data query is scoped to the caller's `organization_id`.
- **Input validation:** Pydantic schemas on every request; GeoJSON geometry validated and
  size-bounded (reject absurdly large polygons).
- **Hardening:** strict CORS allow-list, security headers (CSP, X-Frame-Options,
  X-Content-Type-Options, Referrer-Policy), rate limiting (Redis) on auth + write endpoints,
  request body size limits.
- **Secrets:** all via environment variables / `.env` (never committed). `.env.example` ships
  with placeholders.
- **Auditability:** sensitive actions (login, plot create/delete, role change, event review)
  append to an immutable `AuditLog`.
- **Least privilege:** DB user scoped to the app DB; containers run as non-root; internal
  services (db, redis) are not published to the host network.

---

## 6. Request/data flow (happy path)

1. User logs in → backend verifies Argon2 hash → returns access+refresh JWT.
2. User draws a polygon on the MapLibre map → `POST /api/plots` → stored in PostGIS.
3. Celery **beat** fires `scan_due_plots` on a schedule → enqueues `analyze_plot(plot_id)` per
   due plot.
4. Worker runs the detection pipeline → writes `ChangeEvent`s + thumbnails.
5. Frontend dashboard polls `GET /api/change-events` → renders overlays + a review feed.
6. Analyst reviews/dismisses events; actions are audit-logged.

---

## 7. Repository layout

```
gdApp/
├── ARCHITECTURE.md          # this file
├── README.md                # setup & deploy
├── docker-compose.yml
├── .env.example
├── Caddyfile
├── backend/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── alembic.ini
│   └── app/
│       ├── main.py          # FastAPI app factory, middleware
│       ├── config.py        # pydantic-settings
│       ├── database.py      # engine, session
│       ├── models/          # SQLAlchemy + GeoAlchemy2 models
│       ├── schemas/         # Pydantic request/response
│       ├── api/             # routers: auth, users, plots, change_events, health
│       ├── core/            # security (jwt, hashing), deps, rate limit, audit
│       ├── services/        # imagery (STAC/COG), detection (NDVI)
│       ├── workers/         # celery app + tasks + schedule
│       └── alembic/         # migrations
└── frontend/
    ├── Dockerfile
    ├── package.json
    └── src/
        ├── app/             # Next.js App Router pages
        ├── components/      # Map, PlotEditor, EventFeed, ...
        └── lib/             # api client, auth context, types
```

---

## 8. Scaling & future work

- **Now (MVP):** single VPS, all-in-one Compose, NDVI detector, polling dashboard.
- **Later:** ML-based detector; WebSocket/SSE live alerts; email/Slack notifications;
  commercial high-res imagery provider; tile server for serving processed rasters;
  separate worker pool / autoscaling; object storage (S3/MinIO) for thumbnails;
  per-plot custom detection thresholds & schedules.
