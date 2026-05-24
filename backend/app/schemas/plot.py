import uuid
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field


class PlotCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=2000)
    geometry: dict[str, Any] = Field(description="GeoJSON Polygon (EPSG:4326)")
    monitoring_enabled: bool = True
    baseline_date: date | None = None


class PlotUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    monitoring_enabled: bool | None = None
    baseline_date: date | None = None
    geometry: dict[str, Any] | None = Field(default=None, description="Replacement GeoJSON Polygon")


class PlotOut(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    name: str
    description: str
    geometry: dict[str, Any] | None
    monitoring_enabled: bool
    baseline_date: date | None
    last_checked_at: datetime | None
    created_at: datetime
    area_m2: float
