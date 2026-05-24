import enum
import uuid
from datetime import date, datetime

from geoalchemy2 import Geometry
from sqlalchemy import Date, DateTime, Enum, Float, ForeignKey, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class EventStatus(str, enum.Enum):
    new = "new"
    reviewed = "reviewed"
    dismissed = "dismissed"


class ChangeEvent(Base):
    __tablename__ = "change_events"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    )
    plot_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("plots.id", ondelete="CASCADE"), index=True
    )

    # Footprint of detected disturbance within the plot.
    geom: Mapped[object | None] = mapped_column(
        Geometry(geometry_type="MULTIPOLYGON", srid=4326, spatial_index=False), nullable=True
    )

    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    baseline_scene_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    current_scene_date: Mapped[date | None] = mapped_column(Date, nullable=True)

    change_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    area_changed_m2: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    status: Mapped[EventStatus] = mapped_column(
        Enum(EventStatus, name="eventstatus"), default=EventStatus.new, nullable=False, index=True
    )

    before_thumb: Mapped[str | None] = mapped_column(String(500), nullable=True)
    after_thumb: Mapped[str | None] = mapped_column(String(500), nullable=True)
    diff_thumb: Mapped[str | None] = mapped_column(String(500), nullable=True)

    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    plot: Mapped["Plot"] = relationship(back_populates="change_events")  # noqa: F821
