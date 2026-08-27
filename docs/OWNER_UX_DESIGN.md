# gdApp — Owner-Facing UX Redesign (Brainstorm → Design)

> Status: **design / not yet implemented.** Produced via the brainstorming process.
> Persona shift: reorient gdApp from an *analyst tool* toward a *self-serve land/asset owner*.

---

## 1. Understanding Summary

- **What:** Product/UX improvements (not a rewrite, not a detection-algorithm change) that
  reorient gdApp toward land/asset owners.
- **Who:** Self-serve owners/managers of their own parcels (estates, conservation land,
  utilities, smallholdings). Non-technical, likely mobile, low-frequency usage, low jargon
  tolerance. They add their own land and manage their own alerts.
- **Core job-to-be-done:** *"Tell me simply whether anything happened on my land — and only
  bother me when it matters."*
- **Product metaphor (north star):** a **smoke detector for your land** — silent until it
  matters, screams clearly when it does, trusted without understanding the chemistry.
- **Today's reality (from code):** Functional single-page dashboard; manual polygon drawing;
  flat plot + event lists; technical labels (`change_score`, NDVI %, disturbed m²); **no
  notifications**; no at-a-glance health; no plain-language explanations; no export;
  desktop-first layout.

## 2. Assumptions

1. Keep the existing stack (Next.js 14 + FastAPI + Celery/PostGIS); improvements are additive.
2. Owners use a **responsive web app**, not a native mobile app.
3. **Email** is the first notification channel (SMS/push later).
4. Modest scale — tens of orgs, a handful of plots each — optimize for clarity, not throughput.
5. Existing RBAC (admin/analyst/viewer) and multi-tenant (`organization_id`) model stay.
6. Detection stays as-is (Sentinel-2 NDVI, ~10 m, multi-day revisit). The UI must **set
   expectations** about coarse resolution and slow cadence rather than change the engine.

## 3. Non-functional notes

- **Performance:** Status home must render from a single cheap aggregate query (counts per
  plot), not N event fetches. Target < 300 ms server-side for a typical org.
- **Reliability:** Email alerts must be idempotent (never double-send for one event) and must
  degrade gracefully if the mail provider is down (queue + retry, don't lose the event).
- **Privacy:** Alert emails contain location-revealing thumbnails — links should require auth
  to view full detail; the email itself stays minimal.
- **Maintainability:** The property-health **state model** is defined once (backend) and
  reused by the home view, the alerts, and the API — not re-derived in three places.

---

## 4. Decision Log

| # | Decision | Alternatives considered | Why |
|---|---|---|---|
| D1 | Target persona = **self-serve land/asset owner** | Compliance/enforcement; analyst/consultant | User's call. Drives a simplicity-first, low-jargon, alert-driven product. |
| D2 | Focus this round on **Product/UX**, additive to current stack | Detection quality; production-readiness; full audit | User's chosen focus. Highest perceived-value-per-effort for this persona. |
| D3 | **Status-first home** is iteration 1's anchor | Email alerts; onboarding; plain-language events | User's pick. Mostly frontend, no new infra, and it establishes the shared *health state model* the other features reuse. |
| D4 | Define a single **property-health state model** in the backend | Compute states ad-hoc in the frontend | One source of truth; alerts + API + UI stay consistent (NFR: maintainability). |
| D5 | First notification channel = **email** | SMS, push/PWA first | Cheapest, universal, no app install. Others layer on later behind the same state model. |
| D6 | UI must **set expectations** about Sentinel-2 limits | Hide the limitation | Prevents "is it broken?" when silence actually means "all clear." Trust is the whole product. |

---

## 5. Final design — Iteration 1: Status-first home

### 5.1 Property-health state model (shared foundation)

Derive one state per plot. Most inputs already exist (`last_checked_at`,
`monitoring_enabled`, and a count of `new`-status change events for the plot):

| State | Condition | Owner reads it as |
|---|---|---|
| `attention` ⚠️ | ≥1 change event with status `new` | "Something happened — look." |
| `all_clear` ✅ | checked within expected window, 0 new events | "My land is fine." |
| `awaiting_first_scan` ⏳ | `last_checked_at` is null | "Just added, give it time." |
| `stale` ☁️ | last check older than expected cadence (e.g. cloud-blocked) | "Waiting for clear sky." |
| `monitoring_off` ⏸️ | `monitoring_enabled = false` | "I paused this." |

> Severity ordering for sorting: `attention` > `stale` > `awaiting_first_scan` >
> `monitoring_off` > `all_clear`.

**Backend support:** add `new_event_count` and derived `status` to the plot list response
(or a dedicated `GET /plots/summary`) so the home renders in one request.

### 5.2 Layout

```
┌─────────────────────────────────────────────────────────┐
│  ⚠️  1 of 3 properties needs your attention               │  ← portfolio banner
├───────────────┬───────────────┬───────────────┬──────────┤
│  North Field  │  Coastal Lot  │  Hill Parcel  │          │
│  ⚠️ New activity│ ✅ All clear   │ ⏳ Awaiting    │  cards   │
│  [mini-map]   │  [mini-map]   │   first scan  │  sorted  │
│  2 new events │  checked 2d   │  added today  │  by      │
│  ~0.18 ha NE  │  next ~3d     │               │  severity│
│  [Review →]   │  [View]       │  [View]       │          │
└───────────────┴───────────────┴───────────────┴──────────┘
```

- **Portfolio banner:** one sentence — "All clear across 3 properties" or "⚠️ 1 of 3 needs
  your attention." This is the at-a-glance answer.
- **Cards sorted by severity** — anything needing attention floats to the top-left.
- **Each card:** name, status pill, mini-map/thumbnail, last-checked / next-check, new-event
  count, one primary action (`Review →` for attention, `View` otherwise).
- Clicking a card opens the **existing** plot+map+events detail (reuse current dashboard as
  the drill-down — not thrown away, demoted to a detail view).

### 5.3 Plain-language pairing (folded in, cheap)

Since cards show a one-line summary, build the **plain-language event string** now and reuse
it on the card *and* (later) in alert emails:
> "Possible **land clearing** — ~**0.18 ha** near the **north-east corner**, around **May 28**."
Severity badge (**Minor/Moderate/Major**) derived from `area_changed_m2` + `change_score`;
raw numbers move behind a "Details" expander.

### 5.4 Edge cases & expectation-setting

- **No properties yet:** the home *is* the onboarding entry — big "Add your first property" CTA.
- **Never-scanned plot:** `awaiting_first_scan` + "First results can take a few days."
- **Coarse-resolution caveat:** a small persistent note ("Detects changes larger than ~10 m").
- **Viewer role:** sees status + detail, no review/manage actions (existing `canManage` gate).

### 5.5 Out of scope for iteration 1 (sequenced next)

1. **Email alerts + self-managed preferences** — reuses §5.1 state model + §5.3 language.
2. **Easier onboarding** (address search / pin+radius / upload).
3. **Evidence export** (PDF / share link).
4. **Reassurance timeline**, responsive/mobile polish, SMS/push.

---

## 6. Risks & open questions

- **R1 — `stale`/cloud-blocked needs data: ✅ VERIFIED — blocker confirmed.** Traced
  `analyze_plot` (`backend/app/workers/tasks.py:58`) + `run_detection`
  (`backend/app/services/detection.py:116`). Every "no event" branch
  (`insufficient_scenes`, `no_new_scene`, AOI-too-small, and genuine below-threshold
  no-change) updates `last_checked_at` but **persists nothing about why** — the outcome lives
  only in the Celery return dict + log lines (ephemeral). The DB cannot distinguish "compared
  two real images, found nothing" (✅ all_clear) from "never found a usable image"
  (☁️ stale). **Fix before building the cards** — minimal:
  - `Plot.last_scan_status` enum: `ok | no_change | insufficient_scenes | no_new_scene | aoi_too_small | error`
  - `Plot.last_observed_at`: date of the most recent scene **actually compared** (≠ `last_checked_at` = last *attempt*)
  - Set both in each branch of `analyze_plot`; ~5 lines + a one-column-pair Alembic migration.
- **R2 — "All clear" is a trust claim: ✅ VERIFIED — the trap is live.** `last_checked_at` is
  "last *attempted*," not "last *compared*": a perpetually cloud-blocked plot refreshes it
  every scan interval while never being analyzed. So `all_clear` MUST be tied to
  `last_observed_at` within a freshness window (from R1), never to `last_checked_at`.
- **R3 — Severity mapping** (area+score → Minor/Moderate/Major) needs real-data calibration to
  avoid crying wolf. Start conservative; revisit with real events.
- **Q1 — Sub-properties:** can one "property" be multiple polygons? Current model is 1 plot =
  1 polygon. Owners may think in "my farm" = several fields. (Defer; note for onboarding.)
