"""Who is in the field, for coordinators. A volunteer's own calls are in me.py."""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from geoalchemy2 import Geography, Geometry
from pydantic import BaseModel
from sqlalchemy import cast, func, select

from app.auth.rbac import require_roles
from app.db.geo import make_point
from app.db.models import HelpRequest, User, VolunteerProfile
from app.dependencies import SessionDep
from app.requests.service import COORDINATOR_ROLES
from app.requests.state_machine import HELD

router = APIRouter(prefix="/volunteers", tags=["volunteers"])


class VolunteerOut(BaseModel):
    id: uuid.UUID
    name: str
    capabilities: list[str]
    lat: float
    lng: float
    last_seen_at: datetime | None
    active_tasks: int
    distance_m: float | None


@router.get(
    "/active",
    summary="Available volunteers, nearest first when a point is given",
    dependencies=[Depends(require_roles(*COORDINATOR_ROLES))],
)
async def active(
    session: SessionDep,
    lat: Annotated[float | None, Query(ge=-90, le=90)] = None,
    lng: Annotated[float | None, Query(ge=-180, le=180)] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
) -> list[VolunteerOut]:
    point = VolunteerProfile.last_location
    tasks = (
        select(func.count())
        .where(HelpRequest.claimed_by == User.id, HelpRequest.status.in_(HELD))
        .correlate(User)
        .scalar_subquery()
    )
    here = None
    if lat is not None and lng is not None:
        here = func.ST_Distance(point, cast(make_point(lat, lng), Geography))

    query = (
        select(
            User.id,
            User.name,
            VolunteerProfile.capabilities,
            func.ST_Y(cast(point, Geometry)),
            func.ST_X(cast(point, Geometry)),
            VolunteerProfile.last_seen_at,
            tasks,
            *([here] if here is not None else []),
        )
        .join(VolunteerProfile, VolunteerProfile.user_id == User.id)
        .where(User.is_active, VolunteerProfile.is_available, point.is_not(None))
        .order_by(here if here is not None else User.name)
        .limit(limit)
    )
    return [
        VolunteerOut(
            id=row[0],
            name=row[1],
            capabilities=row[2],
            lat=row[3],
            lng=row[4],
            last_seen_at=row[5],
            active_tasks=row[6],
            distance_m=round(row[7], 1) if here is not None else None,
        )
        for row in await session.execute(query)
    ]
