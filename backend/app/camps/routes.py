"""Relief camps. Updating occupancy arrives in Phase 6."""

import uuid

from fastapi import APIRouter, Depends
from geoalchemy2 import Geometry
from pydantic import BaseModel
from sqlalchemy import cast, func, select

from app.auth.rbac import require_authenticated
from app.db.models import CampInventory, ReliefCamp
from app.dependencies import SessionDep

router = APIRouter(prefix="/camps", tags=["camps"])


class CampOut(BaseModel):
    id: uuid.UUID
    name: str
    area: str | None
    address: str | None
    lat: float
    lng: float
    capacity: int
    occupancy: int
    free: int
    is_open: bool
    low_items: list[str]


@router.get(
    "", summary="Relief camps and their free space", dependencies=[Depends(require_authenticated)]
)
async def list_camps(session: SessionDep) -> list[CampOut]:
    low: dict[uuid.UUID, list[str]] = {}
    for camp_id, item in await session.execute(
        select(CampInventory.camp_id, CampInventory.item)
        .where(CampInventory.quantity <= CampInventory.low_threshold)
        .order_by(CampInventory.item)
    ):
        low.setdefault(camp_id, []).append(item)

    point = cast(ReliefCamp.location, Geometry)
    rows = await session.execute(
        select(ReliefCamp, func.ST_Y(point), func.ST_X(point)).order_by(ReliefCamp.name)
    )
    return [
        CampOut(
            id=camp.id,
            name=camp.name,
            area=camp.area,
            address=camp.address,
            lat=lat,
            lng=lng,
            capacity=camp.capacity,
            occupancy=camp.occupancy,
            free=max(0, camp.capacity - camp.occupancy),
            is_open=camp.is_open,
            low_items=low.get(camp.id, []),
        )
        for camp, lat, lng in rows
    ]
