import os
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.core.audit import log_action
from app.core.deps import get_current_user, require_analyst
from app.database import get_db
from app.models import ChangeEvent, EventStatus, User
from app.schemas.change_event import ChangeEventOut, ChangeEventStatusUpdate
from app.services.geo import db_geom_to_geojson

router = APIRouter()

_THUMB_FIELDS = {"before": "before_thumb", "after": "after_thumb", "diff": "diff_thumb"}


def _get_event(db: Session, user: User, event_id: uuid.UUID) -> ChangeEvent:
    event = db.get(ChangeEvent, event_id)
    if event is None or event.organization_id != user.organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Change event not found")
    return event


def _thumb_url(event: ChangeEvent, kind: str, value: str | None) -> str | None:
    # API-base-relative path; the frontend client prepends NEXT_PUBLIC_API_BASE.
    return f"/change-events/{event.id}/thumbnail/{kind}" if value else None


def _to_out(event: ChangeEvent) -> ChangeEventOut:
    return ChangeEventOut(
        id=event.id,
        plot_id=event.plot_id,
        organization_id=event.organization_id,
        status=event.status,
        change_score=event.change_score,
        area_changed_m2=event.area_changed_m2,
        detected_at=event.detected_at,
        baseline_scene_date=event.baseline_scene_date,
        current_scene_date=event.current_scene_date,
        geometry=db_geom_to_geojson(event.geom),
        before_thumb_url=_thumb_url(event, "before", event.before_thumb),
        after_thumb_url=_thumb_url(event, "after", event.after_thumb),
        diff_thumb_url=_thumb_url(event, "diff", event.diff_thumb),
        reviewed_at=event.reviewed_at,
    )


@router.get("", response_model=list[ChangeEventOut])
def list_events(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    plot_id: uuid.UUID | None = Query(default=None),
    status_filter: EventStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[ChangeEventOut]:
    stmt = select(ChangeEvent).where(ChangeEvent.organization_id == user.organization_id)
    if plot_id is not None:
        stmt = stmt.where(ChangeEvent.plot_id == plot_id)
    if status_filter is not None:
        stmt = stmt.where(ChangeEvent.status == status_filter)
    stmt = stmt.order_by(ChangeEvent.detected_at.desc()).limit(limit).offset(offset)
    return [_to_out(e) for e in db.scalars(stmt).all()]


@router.get("/{event_id}", response_model=ChangeEventOut)
def get_event(
    event_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ChangeEventOut:
    return _to_out(_get_event(db, user, event_id))


@router.patch("/{event_id}/status", response_model=ChangeEventOut)
def update_status(
    event_id: uuid.UUID,
    payload: ChangeEventStatusUpdate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_analyst),
) -> ChangeEventOut:
    event = _get_event(db, user, event_id)
    event.status = payload.status
    event.reviewed_by = user.id
    event.reviewed_at = datetime.now(timezone.utc)
    log_action(
        db,
        action="change_event_status",
        actor_id=user.id,
        organization_id=user.organization_id,
        target_type="change_event",
        target_id=str(event.id),
        request=request,
        detail=payload.status.value,
    )
    db.commit()
    db.refresh(event)
    return _to_out(event)


@router.get("/{event_id}/thumbnail/{kind}")
def get_thumbnail(
    event_id: uuid.UUID,
    kind: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> FileResponse:
    field = _THUMB_FIELDS.get(kind)
    if field is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown thumbnail kind")
    event = _get_event(db, user, event_id)
    filename = getattr(event, field)
    if not filename:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Thumbnail not available")

    # Resolve strictly inside the thumbnail dir (defend against path traversal).
    safe_name = os.path.basename(filename)
    path = os.path.join(settings.thumbnail_dir, safe_name)
    if not os.path.isfile(path):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Thumbnail file missing")
    return FileResponse(path, media_type="image/png")
