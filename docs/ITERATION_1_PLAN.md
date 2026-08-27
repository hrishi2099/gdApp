# Iteration 1 — Status-First Home (Implementation Plan)

> Companion to `OWNER_UX_DESIGN.md`. Delivers the property-health home, with the verified R1
> prerequisite first. Three steps, back-to-front, each independently shippable.

**Heads-up — uncommitted edits:** `git status` shows `backend/app/api/auth.py` and
`backend/app/api/plots.py` already modified (unstaged). Reconcile/inspect those before editing
`plots.py` in Step 1a so this work doesn't clobber them.

---

## Step 0a — Persist scan outcome (the R1 prerequisite)

**Why:** The DB currently can't tell "compared two images, found nothing" (✅) from "never got
a usable image" (☁️). Without this, the home's status cards would lie. See `OWNER_UX_DESIGN.md`
§R1/R2.

### 0a.1 Model — `backend/app/models/plot.py`
Add an enum + two columns:
```python
class ScanStatus(str, enum.Enum):
    ok = "ok"                              # an event was detected
    no_change = "no_change"                # compared, below threshold
    insufficient_scenes = "insufficient_scenes"
    no_new_scene = "no_new_scene"
    aoi_too_small = "aoi_too_small"
    error = "error"

# in Plot:
last_scan_status: Mapped[ScanStatus | None] = mapped_column(
    Enum(ScanStatus, name="scanstatus"), nullable=True
)
last_observed_at: Mapped[date | None] = mapped_column(Date, nullable=True)
# ^ date of the most recent scene ACTUALLY compared (≠ last_checked_at = last attempt)
```

### 0a.2 Migration — `backend/app/alembic/versions/0002_scan_status.py`
Follow the `0001_initial` pattern (create ENUM type with `create_type=False` then
`.create(checkfirst=True)`):
```python
revision = "0002_scan_status"; down_revision = "0001_initial"
def upgrade():
    scanstatus = postgresql.ENUM("ok","no_change","insufficient_scenes",
        "no_new_scene","aoi_too_small","error", name="scanstatus", create_type=False)
    scanstatus.create(op.get_bind(), checkfirst=True)
    op.add_column("plots", sa.Column("last_scan_status", scanstatus, nullable=True))
    op.add_column("plots", sa.Column("last_observed_at", sa.Date(), nullable=True))
def downgrade():
    op.drop_column("plots", "last_observed_at")
    op.drop_column("plots", "last_scan_status")
    postgresql.ENUM(name="scanstatus").drop(op.get_bind(), checkfirst=True)
```

### 0a.3 Detection signals AOI-too-small — `backend/app/services/detection.py`
`run_detection` returns `detected=False` for BOTH "AOI too small" (line ~138) and
"below threshold" — the worker can't currently tell them apart. Add one field:
```python
@dataclass
class DetectionResult:
    detected: bool
    aoi_too_small: bool = False   # NEW
    ...
# in the AOI-too-small branch (~line 140):
return DetectionResult(detected=False, aoi_too_small=True,
                       baseline_date=baseline.date, current_date=current.date)
```

### 0a.4 Worker records status — `backend/app/workers/tasks.py`
Replace `_touch` with a status-aware recorder and set it in every branch:
```python
def _record_scan(plot_id, status, observed=None):
    with SessionLocal() as db:
        plot = db.get(Plot, plot_id)
        if plot is not None:
            plot.last_checked_at = datetime.now(timezone.utc)
            plot.last_scan_status = status
            if observed is not None:
                plot.last_observed_at = observed
            db.commit()
```
- `insufficient_scenes` branch → `_record_scan(pid, ScanStatus.insufficient_scenes)`
- `no_new_scene` branch → `_record_scan(pid, ScanStatus.no_new_scene)`
- detection block (the inline `with SessionLocal()` that sets `last_checked_at`): also set
  ```python
  if result.detected:
      plot.last_scan_status = ScanStatus.ok
      plot.last_observed_at = result.current_date
  elif result.aoi_too_small:
      plot.last_scan_status = ScanStatus.aoi_too_small
  else:
      plot.last_scan_status = ScanStatus.no_change
      plot.last_observed_at = result.current_date
  ```
- *Follow-up (not blocking):* the `except → self.retry` paths don't record `error` after
  retries exhaust. Acceptable for v1; note for a later pass.

---

## Step 1a — Expose health + new_event_count on the API

### 1a.1 Config — `backend/app/config.py`
```python
plot_freshness_days: int = 14   # "all clear" only if observed within this window
```
(Generous: Sentinel-2 ~5-day revisit + cloud gaps.)

### 1a.2 Schema — `backend/app/schemas/plot.py`
Add to `PlotOut`:
```python
health: str                       # attention | all_clear | stale | awaiting_first_scan | too_small | monitoring_off
new_event_count: int
last_observed_at: date | None
```
> `health` is **derived** (UI state). `last_scan_status`/`last_observed_at` stay the raw
> persisted truth. Keep them distinct.

### 1a.3 API — `backend/app/api/plots.py`
Pure derive function (also the unit-test target):
```python
def _derive_health(plot, new_count, freshness_days) -> str:
    if not plot.monitoring_enabled:                 return "monitoring_off"
    if new_count > 0:                               return "attention"
    if plot.last_scan_status == ScanStatus.aoi_too_small: return "too_small"
    if plot.last_scan_status is None or plot.last_checked_at is None: return "awaiting_first_scan"
    if plot.last_observed_at is None:               return "stale"   # attempted, never got imagery
    age = (date.today() - plot.last_observed_at).days
    return "all_clear" if age <= freshness_days else "stale"
```
`list_plots`: one aggregate query for new-event counts, then derive per plot:
```python
counts = dict(db.execute(
    select(ChangeEvent.plot_id, func.count())
    .where(ChangeEvent.organization_id == user.organization_id,
           ChangeEvent.status == EventStatus.new)
    .group_by(ChangeEvent.plot_id)
).all())
return [_to_out(p, counts.get(p.id, 0)) for p in plots]
```
`_to_out(plot, new_count=0)` gains the param, fills `health`/`new_event_count`/`last_observed_at`.
Single-plot `get_plot` does a scalar count for that one plot; `create`/`update` pass 0.

### 1a.4 Backend test — `backend/tests/test_health.py` (new)
No test harness exists yet — start one here. `_derive_health` is pure: table-test every branch
(monitoring_off, attention, too_small, awaiting, stale-no-imagery, all_clear-in-window,
stale-stale). Cheapest possible coverage of the trust-critical logic.

---

## Step 1b — Status-first home (frontend)

### 1b.1 Types — `frontend/src/lib/types.ts`
Extend `Plot`:
```ts
health: "attention" | "all_clear" | "stale" | "awaiting_first_scan" | "too_small" | "monitoring_off";
new_event_count: number;
last_observed_at: string | null;
```

### 1b.2 Plain-language helper — `frontend/src/lib/events.ts` (new)
- `severity(ev): "Minor" | "Moderate" | "Major"` from `area_changed_m2` (+`change_score`).
- `summarize(ev): string` → "Possible land clearing — ~0.18 ha, around May 28."
  (Reuse the existing `fmtArea` from `dashboard/page.tsx` — lift it here so cards + future
  alert emails share one formatter.)
- *Optional stretch:* compass direction ("north-east corner") from event-vs-plot centroid
  bearing. Defer if it adds time.

### 1b.3 Home component — `frontend/src/components/PortfolioHome.tsx` (new)
- **Banner:** derive from plots — "✅ All clear across N properties" / "⚠️ M of N need attention".
- **Card grid:** sort by severity (`attention > stale > awaiting > too_small > monitoring_off >
  all_clear`); each card = name, status pill, `last_observed_at`/last-checked, new-event count,
  one primary action.
- **Empty state:** big "Add your first property" CTA (doubles as onboarding entry).

### 1b.4 Wire into dashboard — `frontend/src/app/dashboard/page.tsx`
**Recommended (low-churn) for iteration 1:** render `PortfolioHome` as the default; selecting a
card sets the existing `selectedPlotId` and reveals the current map + scoped events layout (which
already supports plot selection) as the drill-down. No new routing.
**Alternative (cleaner, more churn):** route split `dashboard/plots/[id]/page.tsx`. Defer to a
later tidy-up.

### 1b.5 Status pill styles
Add badge classes for the six health states (reuse existing `.badge` pattern; map to the
✅/⚠️/⏳/☁️/⏸️ palette).

---

## Verification

- **Backend:** run the `_derive_health` table test. Manually exercise `analyze_plot` against a
  plot with <2 scenes → confirm `last_scan_status = insufficient_scenes` persisted.
- **End-to-end (use the `run`/`verify` skills):** `docker compose up`, create a plot, confirm
  the card shows ⏳ awaiting → after a scan, ✅/⚠️/☁️ as appropriate; confirm a cloud-blocked
  plot reads ☁️ stale, not a false "all clear."

## Effort (rough)
- Step 0a: ~1–2 h (model + migration + worker + detection field)
- Step 1a: ~1 h (schema + derive + config + test)
- Step 1b: ~3–4 h (types + helper + PortfolioHome + wiring + styles)

## Out of scope (next iterations, per design doc)
Email alerts + preferences · easier onboarding · evidence export · reassurance timeline ·
responsive/mobile · `error` scan-status recording.
