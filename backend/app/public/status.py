"""The public status page: counts and availability, never a person or a request.

Nothing here carries a name, a phone number, a message, a request id or a point on the map.
The only places are neighbourhood centres from the bundled list, rounded to about a kilometre.
"""

from datetime import UTC, datetime
from functools import cache
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ai.geocoding.gazetteer import load_gazetteer
from app.db.models import HelpRequest, ReliefCamp, RequestStatus
from app.requests.state_machine import HELD

Availability = Literal["space_available", "nearly_full", "full", "closed"]
# At this share of beds taken a camp is "nearly full".
NEARLY_FULL_PERCENT = 85


class PublicTotals(BaseModel):
    waiting: int = Field(description="Approved requests nobody has taken yet")
    being_helped: int
    resolved: int
    camps_open: int
    camps_with_space: int


class PublicArea(BaseModel):
    area: str | None = Field(description="Neighbourhood, or null for requests outside the list")
    waiting: int
    being_helped: int
    centre_lat: float | None = Field(description="Neighbourhood centre, to 2 decimal places")
    centre_lng: float | None


class PublicCamp(BaseModel):
    camp: str
    area: str | None
    availability: Availability


class PublicStatus(BaseModel):
    updated_at: datetime
    totals: PublicTotals
    areas: list[PublicArea]
    camps: list[PublicCamp]


@cache
def _centres() -> dict[str, tuple[float, float]]:
    return {
        place.name: (round(place.lat, 2), round(place.lng, 2))
        for place in load_gazetteer()
        if place.type == "neighbourhood"
    }


def availability(capacity: int, occupancy: int, is_open: bool) -> Availability:
    if not is_open:
        return "closed"
    if occupancy >= capacity:
        return "full"
    if occupancy * 100 >= capacity * NEARLY_FULL_PERCENT:
        return "nearly_full"
    return "space_available"


async def public_status(session: AsyncSession, now: datetime | None = None) -> PublicStatus:
    status = HelpRequest.status
    rows = await session.execute(
        select(
            HelpRequest.area,
            func.count().filter(status == RequestStatus.OPEN),
            func.count().filter(status.in_(HELD)),
            func.count().filter(status == RequestStatus.RESOLVED),
        )
        .where(status.in_((RequestStatus.OPEN, RequestStatus.RESOLVED, *HELD)))
        .group_by(HelpRequest.area)
    )
    centres = _centres()
    areas: list[PublicArea] = []
    waiting = being_helped = resolved = 0
    for area, open_count, held_count, resolved_count in rows:
        waiting += open_count
        being_helped += held_count
        resolved += resolved_count
        if open_count or held_count:
            centre = centres.get(area) if area else None
            areas.append(
                PublicArea(
                    area=area,
                    waiting=open_count,
                    being_helped=held_count,
                    centre_lat=centre[0] if centre else None,
                    centre_lng=centre[1] if centre else None,
                )
            )
    areas.sort(key=lambda a: (-(a.waiting + a.being_helped), a.area or ""))

    camps = [
        PublicCamp(
            camp=camp.name,
            area=camp.area,
            availability=availability(camp.capacity, camp.occupancy, camp.is_open),
        )
        for camp in await session.scalars(select(ReliefCamp).order_by(ReliefCamp.name))
    ]
    return PublicStatus(
        updated_at=now or datetime.now(UTC),
        totals=PublicTotals(
            waiting=waiting,
            being_helped=being_helped,
            resolved=resolved,
            camps_open=sum(c.availability != "closed" for c in camps),
            camps_with_space=sum(
                c.availability in ("space_available", "nearly_full") for c in camps
            ),
        ),
        areas=areas,
        camps=camps,
    )
