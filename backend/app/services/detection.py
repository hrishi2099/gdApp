"""NDVI-differencing change detector.

Compares a baseline and a current Sentinel-2 scene over the plot AOI. A strong drop
in NDVI is the typical signature of new ground disturbance (roads, excavation,
clearing, vegetation removal). Produces a footprint geometry, a score, and
before/after/diff PNG thumbnails.

The detector is intentionally simple and explainable; it sits behind `run_detection`
so an ML model can replace it later without touching the worker/API.
"""
from __future__ import annotations

import logging
import os
import uuid
from dataclasses import dataclass
from datetime import date

import numpy as np
from PIL import Image
from rasterio.features import shapes as raster_shapes
from rasterio.warp import transform_geom
from shapely.geometry import MultiPolygon, mapping, shape
from shapely.ops import unary_union

from app.config import settings
from app.services import imagery
from app.services.imagery import BBox, Scene

logger = logging.getLogger(__name__)

_THUMB_MAX_PX = 512


@dataclass
class DetectionResult:
    detected: bool
    change_score: float = 0.0
    area_changed_m2: float = 0.0
    geometry: dict | None = None  # GeoJSON MultiPolygon, EPSG:4326
    baseline_date: date | None = None
    current_date: date | None = None
    before_thumb: str | None = None
    after_thumb: str | None = None
    diff_thumb: str | None = None


def _ndvi(red: np.ndarray, nir: np.ndarray) -> np.ndarray:
    denom = nir + red
    with np.errstate(divide="ignore", invalid="ignore"):
        ndvi = np.where(denom == 0, 0.0, (nir - red) / denom)
    return ndvi.astype("float32")


def _crop_common(*arrays: np.ndarray) -> list[np.ndarray]:
    h = min(a.shape[0] for a in arrays)
    w = min(a.shape[1] for a in arrays)
    return [a[:h, :w] for a in arrays]


def _mask_to_geojson(mask: np.ndarray, transform, crs) -> dict | None:
    polys = [
        shape(geom)
        for geom, val in raster_shapes(mask.astype("uint8"), mask=mask, transform=transform)
        if val == 1
    ]
    if not polys:
        return None
    merged = unary_union(polys)
    reprojected = transform_geom(crs, "EPSG:4326", mapping(merged))
    geom = shape(reprojected)
    if geom.geom_type == "Polygon":
        geom = MultiPolygon([geom])
    return mapping(geom)


def _downscale(arr: np.ndarray) -> np.ndarray:
    h, w = arr.shape[:2]
    scale = max(h, w) / _THUMB_MAX_PX
    if scale <= 1:
        return arr
    img = Image.fromarray(arr)
    img = img.resize((max(1, int(w / scale)), max(1, int(h / scale))))
    return np.asarray(img)


def _save_rgb_thumb(scene: Scene, bbox: BBox, path: str) -> bool:
    href = scene.assets.get(imagery.ImageryProvider.VISUAL)
    try:
        if href:
            arr = imagery.read_rgb(href, bbox)
        else:
            band, _, _ = imagery.read_band(scene.assets[imagery.ImageryProvider.NIR], bbox)
            arr = imagery._stretch_uint8(band[:, :, None])
            arr = np.repeat(arr, 3, axis=2)
        Image.fromarray(_downscale(arr)).save(path)
        return True
    except Exception:
        logger.warning("Failed to render RGB thumbnail for scene %s", scene.id, exc_info=True)
        return False


def _save_diff_thumb(delta: np.ndarray, mask: np.ndarray, path: str) -> bool:
    try:
        norm = np.clip((delta + 1.0) / 2.0, 0.0, 1.0)
        gray = (norm * 255).astype("uint8")
        rgb = np.stack([gray, gray, gray], axis=-1)
        rgb[mask] = (255, 40, 40)  # highlight disturbance in red
        Image.fromarray(_downscale(rgb)).save(path)
        return True
    except Exception:
        logger.warning("Failed to render diff thumbnail", exc_info=True)
        return False


def run_detection(
    bbox: BBox,
    baseline: Scene,
    current: Scene,
    *,
    threshold: float | None = None,
    min_area_m2: float | None = None,
    out_dir: str | None = None,
    event_id: uuid.UUID | None = None,
) -> DetectionResult:
    threshold = settings.ndvi_change_threshold if threshold is None else threshold
    min_area_m2 = settings.min_change_area_m2 if min_area_m2 is None else min_area_m2
    out_dir = out_dir or settings.thumbnail_dir
    event_id = event_id or uuid.uuid4()

    P = imagery.ImageryProvider
    red_b, _, _ = imagery.read_band(baseline.assets[P.RED], bbox)
    nir_b, _, _ = imagery.read_band(baseline.assets[P.NIR], bbox)
    red_c, transform, crs = imagery.read_band(current.assets[P.RED], bbox)
    nir_c, _, _ = imagery.read_band(current.assets[P.NIR], bbox)

    red_b, nir_b, red_c, nir_c = _crop_common(red_b, nir_b, red_c, nir_c)
    if red_c.shape[0] < 2 or red_c.shape[1] < 2:
        logger.info("AOI too small for 10 m imagery (%sx%s)", *red_c.shape)
        return DetectionResult(detected=False, baseline_date=baseline.date, current_date=current.date)

    valid = (red_b > 0) & (nir_b > 0) & (red_c > 0) & (nir_c > 0)
    delta = _ndvi(red_c, nir_c) - _ndvi(red_b, nir_b)
    change_mask = (delta < -threshold) & valid

    pixel_area = abs(transform.a * transform.e)  # m^2/pixel in the scene's UTM CRS
    changed_pixels = int(change_mask.sum())
    area_changed = changed_pixels * pixel_area
    total_valid = int(valid.sum()) or 1
    change_score = round(changed_pixels / total_valid, 4)

    if area_changed < min_area_m2:
        return DetectionResult(
            detected=False,
            change_score=change_score,
            area_changed_m2=area_changed,
            baseline_date=baseline.date,
            current_date=current.date,
        )

    geometry = _mask_to_geojson(change_mask, transform, crs)

    os.makedirs(out_dir, exist_ok=True)
    before_name = f"{event_id}_before.png"
    after_name = f"{event_id}_after.png"
    diff_name = f"{event_id}_diff.png"
    has_before = _save_rgb_thumb(baseline, bbox, os.path.join(out_dir, before_name))
    has_after = _save_rgb_thumb(current, bbox, os.path.join(out_dir, after_name))
    has_diff = _save_diff_thumb(delta, change_mask, os.path.join(out_dir, diff_name))

    return DetectionResult(
        detected=True,
        change_score=change_score,
        area_changed_m2=area_changed,
        geometry=geometry,
        baseline_date=baseline.date,
        current_date=current.date,
        before_thumb=before_name if has_before else None,
        after_thumb=after_name if has_after else None,
        diff_thumb=diff_name if has_diff else None,
    )
