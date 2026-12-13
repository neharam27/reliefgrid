import uuid
from datetime import datetime

from geoalchemy2 import Geography, WKBElement
from sqlalchemy import CheckConstraint, ForeignKey, Index, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, updated_at, uuid_pk
from app.db.geo import SRID


class ReliefCamp(Base):
    __tablename__ = "relief_camps"

    id: Mapped[uuid.UUID] = uuid_pk()
    name: Mapped[str]
    location: Mapped[WKBElement] = mapped_column(Geography("POINT", srid=SRID, spatial_index=False))
    address: Mapped[str | None]
    area: Mapped[str | None]
    capacity: Mapped[int]
    occupancy: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    manager_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    is_open: Mapped[bool] = mapped_column(default=True, server_default=text("true"))
    updated_at: Mapped[datetime] = updated_at()

    __table_args__ = (
        CheckConstraint("occupancy >= 0", name="occupancy_not_negative"),
        Index(None, "location", postgresql_using="gist"),
    )


class CampInventory(Base):
    __tablename__ = "camp_inventory"

    camp_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("relief_camps.id"), primary_key=True)
    item: Mapped[str] = mapped_column(primary_key=True)
    quantity: Mapped[int]
    low_threshold: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    updated_at: Mapped[datetime] = updated_at()

    __table_args__ = (CheckConstraint("quantity >= 0", name="quantity_not_negative"),)
