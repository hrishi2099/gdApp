import uuid
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel

from app.models import EventStatus


class ChangeEventOut(BaseModel):
    id: uuid.UUID
    plot_id: uuid.UUID
    organization_id: uuid.UUID
    status: EventStatus
    change_score: float
    area_changed_m2: float
    detected_at: datetime
    baseline_scene_date: date | None
    current_scene_date: date | None
    geometry: dict[str, Any] | None
    before_thumb_url: str | None
    after_thumb_url: str | None
    diff_thumb_url: str | None
    reviewed_at: datetime | None


class ChangeEventStatusUpdate(BaseModel):
    status: EventStatus
