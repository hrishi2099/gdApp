"""
Standalone Sentinel-2 detection test — no DB, no Celery needed.

Runs the full pipeline against a known deforestation area in Rondônia, Brazil
where large-scale clearing is documented every year. Low cloud cover in the
dry season (June-September) makes it reliable for testing.

Usage (from repo root):
    cd backend
    .venv\Scripts\python scripts/test_sentinel.py

Thumbnails are saved to backend/test_output/.
"""
import sys
import os

# Point PROJ at rasterio's bundled data to avoid conflict with PostGIS's older proj.db
_venv = os.path.join(os.path.dirname(__file__), "..", ".venv")
_proj_data = os.path.abspath(os.path.join(_venv, "Lib", "site-packages", "rasterio", "proj_data"))
os.environ["PROJ_DATA"] = _proj_data
os.environ["PROJ_LIB"] = _proj_data

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from datetime import date
from app.services.imagery import Sentinel2Provider, read_band, ImageryProvider as P
from app.services.detection import run_detection, _ndvi, _crop_common
import numpy as np

# ── Test location ──────────────────────────────────────────────────────────
# Rondonia, Brazil -- one of the world's most actively deforested areas.
# Dry season = June-September → minimal cloud cover, reliable COG reads.
BBOX = (-63.05, -10.50, -62.90, -10.35)   # (minx, miny, maxx, maxy) EPSG:4326

BASELINE_START = date(2021, 7, 1)
BASELINE_END   = date(2021, 9, 1)
CURRENT_START  = date(2023, 7, 1)
CURRENT_END    = date(2023, 9, 1)

OUT_DIR = os.path.join(os.path.dirname(__file__), "..", "test_output")
OUT_DIR = os.path.abspath(OUT_DIR)
os.makedirs(OUT_DIR, exist_ok=True)

print("=" * 60)
print("gdApp — Sentinel-2 integration test")
print("=" * 60)
print(f"BBox:     {BBOX}")
print(f"Baseline: {BASELINE_START} to {BASELINE_END}")
print(f"Current:  {CURRENT_START} to {CURRENT_END}")
print(f"Output:   {OUT_DIR}")
print()

# ── 1. STAC search ─────────────────────────────────────────────────────────
provider = Sentinel2Provider()

print("Searching baseline scenes...")
baseline_scenes = provider.search(BBOX, BASELINE_START, BASELINE_END, max_cloud=30)
print(f"  Found {len(baseline_scenes)} scenes")
for s in baseline_scenes[:5]:
    print(f"    {s.date}  cloud={s.cloud_cover:.1f}%  id={s.id}")

print()
print("Searching current scenes...")
current_scenes = provider.search(BBOX, CURRENT_START, CURRENT_END, max_cloud=30)
print(f"  Found {len(current_scenes)} scenes")
for s in current_scenes[:5]:
    print(f"    {s.date}  cloud={s.cloud_cover:.1f}%  id={s.id}")
print()

if not baseline_scenes or not current_scenes:
    print("ERROR: Not enough scenes. Try widening the date range or raising max_cloud.")
    sys.exit(1)

baseline = baseline_scenes[0]
current  = current_scenes[-1]
print(f"Selected baseline: {baseline.date}  (cloud={baseline.cloud_cover:.1f}%)")
print(f"Selected current:  {current.date}  (cloud={current.cloud_cover:.1f}%)")
print()

# ── 2. Raw band read + NDVI inspection ─────────────────────────────────────
print("Reading bands from COGs...")
red_b, _, _       = read_band(baseline.assets[P.RED], BBOX)
nir_b, _, _       = read_band(baseline.assets[P.NIR], BBOX)
red_c, transform, crs = read_band(current.assets[P.RED], BBOX)
nir_c, _, _       = read_band(current.assets[P.NIR], BBOX)

print(f"  Array shape (baseline RED): {red_b.shape}  — {red_b.shape[0]*red_b.shape[1]} pixels")

red_b, nir_b, red_c, nir_c = _crop_common(red_b, nir_b, red_c, nir_c)

ndvi_b = _ndvi(red_b, nir_b)
ndvi_c = _ndvi(red_c, nir_c)
delta  = ndvi_c - ndvi_b

valid = (red_b > 0) & (nir_b > 0) & (red_c > 0) & (nir_c > 0)

print()
print("NDVI stats (valid pixels only):")
print(f"  Baseline NDVI  — min={ndvi_b[valid].min():.3f}  max={ndvi_b[valid].max():.3f}  mean={ndvi_b[valid].mean():.3f}")
print(f"  Current  NDVI  — min={ndvi_c[valid].min():.3f}  max={ndvi_c[valid].max():.3f}  mean={ndvi_c[valid].mean():.3f}")
print(f"  Delta NDVI     — min={delta[valid].min():.3f}   max={delta[valid].max():.3f}   mean={delta[valid].mean():.3f}")
print()

for thresh in [0.10, 0.15, 0.20, 0.25, 0.30]:
    changed = int(((delta < -thresh) & valid).sum())
    pixel_area = abs(transform.a * transform.e)
    area = changed * pixel_area
    pct = changed / max(int(valid.sum()), 1) * 100
    print(f"  threshold={thresh:.2f} → {changed} px  area={area:.0f} m²  ({pct:.1f}% of valid pixels)")

print()

# ── 3. Full detection run ───────────────────────────────────────────────────
import uuid
event_id = uuid.uuid4()
print(f"Running full detection (threshold=0.20, min_area=200 m²)...")
result = run_detection(
    BBOX,
    baseline,
    current,
    threshold=0.20,
    min_area_m2=200.0,
    out_dir=OUT_DIR,
    event_id=event_id,
)

print()
print("=" * 60)
print("DETECTION RESULT")
print("=" * 60)
print(f"  detected:      {result.detected}")
print(f"  change_score:  {result.change_score}")
print(f"  area_m2:       {result.area_changed_m2:.0f}")
print(f"  baseline_date: {result.baseline_date}")
print(f"  current_date:  {result.current_date}")
if result.detected:
    print(f"  geometry_type: {result.geometry['type']}")
    print()
    print(f"  before thumb:  {OUT_DIR}\\{result.before_thumb}")
    print(f"  after thumb:   {OUT_DIR}\\{result.after_thumb}")
    print(f"  diff thumb:    {OUT_DIR}\\{result.diff_thumb}")
    print()
    print("SUCCESS — open the thumbnails to visually verify the change.")
else:
    print()
    print("No change detected above the threshold.")
    print("Check the NDVI stats above — if delta values look small, the area")
    print("may have been already cleared before the baseline, or cloud cover")
    print("is affecting one of the scenes.")
