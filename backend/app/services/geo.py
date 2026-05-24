"""Geometry helpers: GeoJSON <-> PostGIS, validation, geodesic area.

Only depends on shapely + geoalchemy2 (no rasterio), so it is safe to import
from the API layer.
"""
import math
from typing import Any

from geoalchemy2.shape import from_shape, to_shape
from shapely.geometry import mapping, shape
from shapely.geometry.base import BaseGeometry

_EARTH_RADIUS_M = 6378137.0

# Guardrails to reject abusive/garbage geometries at the API boundary.
MAX_VERTICES = 2000
MAX_AREA_M2 = 2_000_000_000  # 2,000 km^2


class GeometryError(ValueError):
    pass


def geojson_to_shape(geometry: dict[str, Any]) -> BaseGeometry:
    if not isinstance(geometry, dict) or geometry.get("type") != "Polygon":
        raise GeometryError("geometry must be a GeoJSON Polygon")
    try:
        geom = shape(geometry)
    except Exception as exc:  # malformed coordinates
        raise GeometryError(f"invalid geometry: {exc}") from exc
    if geom.is_empty:
        raise GeometryError("geometry is empty")
    if not geom.is_valid:
        raise GeometryError("geometry is not valid (self-intersection?)")
    if _vertex_count(geom) > MAX_VERTICES:
        raise GeometryError(f"geometry has too many vertices (>{MAX_VERTICES})")
    if geodesic_area_m2(geom) > MAX_AREA_M2:
        raise GeometryError("geometry area exceeds the allowed maximum")
    return geom


def shape_to_wkb(geom: BaseGeometry, srid: int = 4326):
    return from_shape(geom, srid=srid)


def db_geom_to_geojson(db_geom: Any) -> dict[str, Any] | None:
    if db_geom is None:
        return None
    return mapping(to_shape(db_geom))


def geometry_payload(db_geom: Any) -> tuple[dict[str, Any] | None, float]:
    """Return (geojson, area_m2) for a stored geometry; ((None, 0.0) if null)."""
    if db_geom is None:
        return None, 0.0
    shp = to_shape(db_geom)
    return mapping(shp), geodesic_area_m2(shp)


def _vertex_count(geom: BaseGeometry) -> int:
    total = 0
    polys = geom.geoms if geom.geom_type.startswith("Multi") else [geom]
    for poly in polys:
        total += len(poly.exterior.coords)
        for ring in poly.interiors:
            total += len(ring.coords)
    return total


def _ring_area(coords: list[tuple[float, float]]) -> float:
    """Spherical ring area (m^2), signed. Algorithm per OGC / mapbox geojson-area."""
    if len(coords) < 3:
        return 0.0
    total = 0.0
    n = len(coords)
    for i in range(n):
        lon1, lat1 = coords[i][0], coords[i][1]
        lon2, lat2 = coords[(i + 1) % n][0], coords[(i + 1) % n][1]
        total += math.radians(lon2 - lon1) * (
            2 + math.sin(math.radians(lat1)) + math.sin(math.radians(lat2))
        )
    return total * _EARTH_RADIUS_M * _EARTH_RADIUS_M / 2.0


def geodesic_area_m2(geom: BaseGeometry) -> float:
    """Approximate geodesic area in square meters for (multi)polygons in EPSG:4326."""
    polys = geom.geoms if geom.geom_type.startswith("Multi") else [geom]
    area = 0.0
    for poly in polys:
        area += abs(_ring_area(list(poly.exterior.coords)))
        for ring in poly.interiors:
            area -= abs(_ring_area(list(ring.coords)))
    return abs(area)
