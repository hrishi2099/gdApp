"""Imagery provider abstraction + Sentinel-2 implementation.

Searches the Earth Search STAC API (AWS Open Data) for Sentinel-2 L2A scenes and
performs *windowed* reads of only the Area-Of-Interest from the remote
Cloud-Optimized GeoTIFFs (no full-scene downloads).

This module imports rasterio/GDAL and is only used by the Celery worker, never by
the web process.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from datetime import date, datetime

# On Windows, PostGIS ships an older proj.db that PROJ rejects.
# If PROJ_DATA is set in the environment (e.g. via .env.dev), honour it before
# rasterio's C extensions initialise PROJ. No-op on Linux/Docker where this
# env var is never set.
if os.environ.get("PROJ_DATA"):
    os.environ.setdefault("PROJ_LIB", os.environ["PROJ_DATA"])

import numpy as np
import rasterio
from pystac_client import Client
from rasterio.warp import transform_bounds
from rasterio.windows import Window, from_bounds
from rasterio.windows import intersection as window_intersection

from app.config import settings

logger = logging.getLogger(__name__)

BBox = tuple[float, float, float, float]  # (minx, miny, maxx, maxy) in EPSG:4326


@dataclass
class Scene:
    id: str
    date: date
    cloud_cover: float
    assets: dict[str, str]  # asset key -> href


def _vsicurl(href: str) -> str:
    if href.startswith("/vsi"):
        return href
    return f"/vsicurl/{href}"


def _aoi_window(ds, bbox: BBox) -> Window:
    left, bottom, right, top = transform_bounds("EPSG:4326", ds.crs, *bbox, densify_pts=21)
    window = from_bounds(left, bottom, right, top, transform=ds.transform).round_offsets().round_lengths()
    full = Window(0, 0, ds.width, ds.height)
    try:
        window = window_intersection(window, full)
    except Exception as exc:  # rasterio raises if windows do not overlap
        raise ValueError("AOI does not overlap scene") from exc
    if window.width < 1 or window.height < 1:
        raise ValueError("AOI does not overlap scene")
    return window


def read_band(href: str, bbox: BBox):
    """Return (array float32, affine transform, crs) for the AOI window of a single band."""
    with rasterio.open(_vsicurl(href)) as ds:
        window = _aoi_window(ds, bbox)
        data = ds.read(1, window=window).astype("float32")
        return data, ds.window_transform(window), ds.crs


def read_rgb(href: str, bbox: BBox) -> np.ndarray:
    """Return an HxWx3 uint8 RGB array for the AOI window (for thumbnails)."""
    with rasterio.open(_vsicurl(href)) as ds:
        window = _aoi_window(ds, bbox)
        count = min(ds.count, 3)
        data = ds.read(list(range(1, count + 1)), window=window)  # (bands, H, W)
        arr = np.transpose(data, (1, 2, 0))
        if arr.shape[2] == 1:
            arr = np.repeat(arr, 3, axis=2)
        if arr.dtype != np.uint8:
            arr = _stretch_uint8(arr)
        return arr


def _stretch_uint8(arr: np.ndarray) -> np.ndarray:
    out = np.zeros(arr.shape, dtype=np.uint8)
    for b in range(arr.shape[2]):
        band = arr[:, :, b].astype("float32")
        valid = band[band > 0]
        if valid.size == 0:
            continue
        lo, hi = np.percentile(valid, [2, 98])
        if hi <= lo:
            hi = lo + 1
        out[:, :, b] = np.clip((band - lo) / (hi - lo) * 255, 0, 255).astype("uint8")
    return out


class ImageryProvider:
    RED = "red"
    NIR = "nir"
    VISUAL = "visual"

    def search(self, bbox: BBox, start: date, end: date, max_cloud: float | None = None) -> list[Scene]:
        raise NotImplementedError


class Sentinel2Provider(ImageryProvider):
    def __init__(self, api_url: str | None = None, collection: str | None = None):
        self.api_url = api_url or settings.stac_api_url
        self.collection = collection or settings.stac_collection

    def search(self, bbox: BBox, start: date, end: date, max_cloud: float | None = None) -> list[Scene]:
        max_cloud = settings.max_cloud_cover if max_cloud is None else max_cloud
        client = Client.open(self.api_url)
        search = client.search(
            collections=[self.collection],
            bbox=list(bbox),
            datetime=f"{start.isoformat()}/{end.isoformat()}",
            query={"eo:cloud_cover": {"lt": max_cloud}},
            max_items=100,
        )

        scenes: list[Scene] = []
        for item in search.items():
            props = item.properties
            dt = props.get("datetime") or props.get("start_datetime")
            if not dt:
                continue
            scene_date = datetime.fromisoformat(dt.replace("Z", "+00:00")).date()
            assets = {
                key: item.assets[key].href
                for key in (self.RED, self.NIR, self.VISUAL)
                if key in item.assets
            }
            if self.RED in assets and self.NIR in assets:
                scenes.append(
                    Scene(
                        id=item.id,
                        date=scene_date,
                        cloud_cover=float(props.get("eo:cloud_cover", 0.0)),
                        assets=assets,
                    )
                )

        scenes.sort(key=lambda s: s.date)
        return scenes


def get_provider() -> ImageryProvider:
    """Single place to swap in a commercial provider later."""
    return Sentinel2Provider()
