from celery import Celery

from app.config import settings

celery = Celery(
    "gdapp",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=["app.workers.tasks"],
)

celery.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    # rasterio/GDAL can leak memory across many scenes; recycle workers periodically.
    worker_max_tasks_per_child=20,
    task_time_limit=900,
    task_soft_time_limit=840,
    beat_schedule={
        "scan-due-plots": {
            "task": "app.workers.tasks.scan_due_plots",
            "schedule": float(settings.scan_interval_minutes * 60),
        }
    },
)
