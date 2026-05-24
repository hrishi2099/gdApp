import uuid
from datetime import datetime, timedelta, timezone

from celery.utils.log import get_task_logger
from geoalchemy2.shape import to_shape
from shapely.geometry import shape as shape_from_geojson
from sqlalchemy import or_, select

from app.config import settings
from app.database import SessionLocal
from app.models import ChangeEvent, Plot
from app.services import imagery
from app.services.detection import run_detection
from app.services.geo import shape_to_wkb
from app.workers.celery_app import celery

logger = get_task_logger(__name__)


def _touch(plot_id: uuid.UUID) -> None:
    with SessionLocal() as db:
        plot = db.get(Plot, plot_id)
        if plot is not None:
            plot.last_checked_at = datetime.now(timezone.utc)
            db.commit()


def _notify(org_id, plot_id, event_id, result) -> None:
    # MVP notification = structured log line. Hook for email/Slack/webhook later.
    logger.info(
        "CHANGE DETECTED org=%s plot=%s event=%s score=%.3f area=%.0fm2",
        org_id,
        plot_id,
        event_id,
        result.change_score,
        result.area_changed_m2,
    )


@celery.task(name="app.workers.tasks.scan_due_plots")
def scan_due_plots() -> dict:
    """Periodic: enqueue analysis for every monitored plot due for a check."""
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=settings.scan_interval_minutes)
    with SessionLocal() as db:
        stmt = (
            select(Plot.id)
            .where(Plot.monitoring_enabled.is_(True))
            .where(or_(Plot.last_checked_at.is_(None), Plot.last_checked_at < cutoff))
        )
        plot_ids = [str(pid) for pid in db.scalars(stmt).all()]

    for pid in plot_ids:
        celery.send_task("app.workers.tasks.analyze_plot", args=[pid])
    logger.info("scan_due_plots queued %d plot(s)", len(plot_ids))
    return {"queued": len(plot_ids)}


@celery.task(name="app.workers.tasks.analyze_plot", bind=True, max_retries=2)
def analyze_plot(self, plot_id: str) -> dict:
    pid = uuid.UUID(plot_id)

    with SessionLocal() as db:
        plot = db.get(Plot, pid)
        if plot is None:
            return {"status": "not_found"}
        if not plot.monitoring_enabled:
            return {"status": "disabled"}
        bbox = tuple(to_shape(plot.geom).bounds)
        org_id = plot.organization_id
        baseline_date = plot.baseline_date

    provider = imagery.get_provider()
    today = datetime.now(timezone.utc).date()
    start = baseline_date or (today - timedelta(days=settings.baseline_lookback_days))

    try:
        scenes = provider.search(bbox, start, today)
    except Exception as exc:
        logger.exception("STAC search failed for plot %s", plot_id)
        raise self.retry(countdown=300, exc=exc)

    if len(scenes) < 2:
        _touch(pid)
        return {"status": "insufficient_scenes", "found": len(scenes)}

    baseline, current = scenes[0], scenes[-1]
    if baseline.date == current.date:
        _touch(pid)
        return {"status": "no_new_scene"}

    event_id = uuid.uuid4()
    try:
        result = run_detection(bbox, baseline, current, event_id=event_id)
    except Exception as exc:
        logger.exception("Detection failed for plot %s", plot_id)
        raise self.retry(countdown=300, exc=exc)

    created = False
    with SessionLocal() as db:
        plot = db.get(Plot, pid)
        if plot is None:
            return {"status": "not_found"}
        plot.last_checked_at = datetime.now(timezone.utc)
        if result.detected:
            geom_wkb = shape_to_wkb(shape_from_geojson(result.geometry)) if result.geometry else None
            db.add(
                ChangeEvent(
                    id=event_id,
                    organization_id=plot.organization_id,
                    plot_id=plot.id,
                    geom=geom_wkb,
                    baseline_scene_date=result.baseline_date,
                    current_scene_date=result.current_date,
                    change_score=result.change_score,
                    area_changed_m2=result.area_changed_m2,
                    before_thumb=result.before_thumb,
                    after_thumb=result.after_thumb,
                    diff_thumb=result.diff_thumb,
                )
            )
            created = True
        db.commit()

    if created:
        _notify(org_id, plot_id, event_id, result)

    return {
        "status": "ok",
        "detected": result.detected,
        "score": result.change_score,
        "area_m2": result.area_changed_m2,
    }
