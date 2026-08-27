import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import log_action
from app.core.deps import get_current_user, require_analyst
from app.database import get_db
from app.models import Plot, User
from app.schemas.plot import PlotCreate, PlotOut, PlotUpdate
from app.services.geo import GeometryError, geojson_to_shape, geometry_payload, shape_to_wkb
from app.workers.celery_app import celery

logger = logging.getLogger(__name__)
router = APIRouter()


def _get_plot(db: Session, user: User, plot_id: uuid.UUID) -> Plot:
    plot = db.get(Plot, plot_id)
    if plot is None or plot.organization_id != user.organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Plot not found")
    return plot


def _to_out(plot: Plot) -> PlotOut:
    geometry, area = geometry_payload(plot.geom)
    return PlotOut(
        id=plot.id,
        organization_id=plot.organization_id,
        name=plot.name,
        description=plot.description,
        geometry=geometry,
        monitoring_enabled=plot.monitoring_enabled,
        baseline_date=plot.baseline_date,
        last_checked_at=plot.last_checked_at,
        created_at=plot.created_at,
        area_m2=area,
    )


def _enqueue_analysis(plot_id: uuid.UUID) -> None:
    try:
        celery.send_task("app.workers.tasks.analyze_plot", args=[str(plot_id)])
    except Exception:  # broker unavailable shouldn't fail the API call
        logger.warning("Could not enqueue analysis for plot %s", plot_id, exc_info=True)


@router.get("", response_model=list[PlotOut])
def list_plots(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> list[PlotOut]:
    plots = db.scalars(
        select(Plot).where(Plot.organization_id == user.organization_id).order_by(Plot.created_at.desc())
    ).all()
    return [_to_out(p) for p in plots]


@router.post("", response_model=PlotOut, status_code=status.HTTP_201_CREATED)
def create_plot(
    request: Request,
    payload: PlotCreate,
    db: Session = Depends(get_db),
    user: User = Depends(require_analyst),
) -> PlotOut:
    try:
        shp = geojson_to_shape(payload.geometry)
    except GeometryError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))

    plot = Plot(
        organization_id=user.organization_id,
        created_by=user.id,
        name=payload.name,
        description=payload.description,
        geom=shape_to_wkb(shp),
        monitoring_enabled=payload.monitoring_enabled,
        baseline_date=payload.baseline_date,
    )
    db.add(plot)
    db.flush()
    log_action(
        db,
        action="plot_create",
        actor_id=user.id,
        organization_id=user.organization_id,
        target_type="plot",
        target_id=str(plot.id),
        request=request,
    )
    db.commit()
    db.refresh(plot)
    _enqueue_analysis(plot.id)
    return _to_out(plot)


@router.get("/{plot_id}", response_model=PlotOut)
def get_plot(
    plot_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> PlotOut:
    return _to_out(_get_plot(db, user, plot_id))


@router.patch("/{plot_id}", response_model=PlotOut)
def update_plot(
    plot_id: uuid.UUID,
    payload: PlotUpdate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_analyst),
) -> PlotOut:
    plot = _get_plot(db, user, plot_id)
    data = payload.model_dump(exclude_unset=True)

    geometry = data.pop("geometry", None)
    geometry_changed = False
    if geometry is not None:
        try:
            shp = geojson_to_shape(geometry)
        except GeometryError as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
        plot.geom = shape_to_wkb(shp)
        geometry_changed = True

    for field, value in data.items():
        setattr(plot, field, value)

    log_action(
        db,
        action="plot_update",
        actor_id=user.id,
        organization_id=user.organization_id,
        target_type="plot",
        target_id=str(plot.id),
        request=request,
    )
    db.commit()
    db.refresh(plot)
    if geometry_changed:
        _enqueue_analysis(plot.id)
    return _to_out(plot)


@router.delete("/{plot_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_plot(
    plot_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_analyst),
) -> None:
    plot = _get_plot(db, user, plot_id)
    db.delete(plot)
    log_action(
        db,
        action="plot_delete",
        actor_id=user.id,
        organization_id=user.organization_id,
        target_type="plot",
        target_id=str(plot_id),
        request=request,
    )
    db.commit()


@router.post("/{plot_id}/analyze", status_code=status.HTTP_202_ACCEPTED)
def analyze_plot_now(
    plot_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_analyst),
) -> dict[str, str]:
    plot = _get_plot(db, user, plot_id)
    log_action(
        db,
        action="plot_analyze",
        actor_id=user.id,
        organization_id=user.organization_id,
        target_type="plot",
        target_id=str(plot.id),
        request=request,
    )
    db.commit()
    _enqueue_analysis(plot.id)
    return {"status": "queued", "plot_id": str(plot.id)}
