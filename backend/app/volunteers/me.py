"""The volunteer's own profile, availability and position."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Self

from fastapi import APIRouter
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import or_, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.geo import make_point
from app.db.models import User, VolunteerProfile
from app.dependencies import ResourcesDep, SessionDep
from app.errors import NotFoundError
from app.realtime.pubsub import Event, publish
from app.requests import queries
from app.requests.routes import Volunteer

# A phone reports often; the database does not need to hear it that often.
MIN_LOCATION_INTERVAL = timedelta(seconds=15)

router = APIRouter(prefix="/volunteers/me", tags=["volunteers"])


class Me(BaseModel):
    id: uuid.UUID
    name: str
    capabilities: list[str]
    is_available: bool
    lat: float | None
    lng: float | None
    last_seen_at: datetime | None


class LocationUpdate(BaseModel):
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    is_available: bool | None = None

    @model_validator(mode="after")
    def _both_or_neither(self) -> Self:
        if (self.lat is None) != (self.lng is None):
            raise ValueError("lat and lng must be given together")
        return self


class LocationSaved(Me):
    location_saved: bool = Field(description="False if a position was saved less than 15 s ago")


async def _me(session: AsyncSession, user: User) -> Me:
    profile = await session.get(VolunteerProfile, user.id, populate_existing=True)
    if profile is None:
        raise NotFoundError("This account has no volunteer profile.")
    lat = lng = None
    if profile.last_location is not None:
        lat, lng = await queries.volunteer_point(session, user.id)
    return Me(
        id=user.id,
        name=user.name,
        capabilities=profile.capabilities,
        is_available=profile.is_available,
        lat=lat,
        lng=lng,
        last_seen_at=profile.last_seen_at,
    )


@router.get("", summary="My volunteer profile")
async def me(user: Volunteer, session: SessionDep) -> Me:
    return await _me(session, user)


@router.post("/location", summary="Report where I am and whether I can take tasks")
async def set_location(
    body: LocationUpdate, user: Volunteer, session: SessionDep, resources: ResourcesDep
) -> LocationSaved:
    now = datetime.now(UTC)
    mine = VolunteerProfile.user_id == user.id
    saved = False
    changed = False
    if body.is_available is not None:
        # Never throttled: going off duty must take effect at once.
        changed = bool(
            await session.scalar(
                update(VolunteerProfile)
                .where(mine, VolunteerProfile.is_available != body.is_available)
                .values(is_available=body.is_available)
                .returning(VolunteerProfile.user_id)
            )
        )
    if body.lat is not None and body.lng is not None:
        saved = bool(
            await session.scalar(
                update(VolunteerProfile)
                .where(
                    mine,
                    or_(
                        VolunteerProfile.last_seen_at.is_(None),
                        VolunteerProfile.last_seen_at <= now - MIN_LOCATION_INTERVAL,
                    ),
                )
                .values(last_location=make_point(body.lat, body.lng), last_seen_at=now)
                .returning(VolunteerProfile.user_id)
            )
        )
    profile = await _me(session, user)
    await session.commit()
    if saved or changed:
        await publish(
            resources.redis,
            Event(
                type="volunteer.moved",
                trace_id=None,
                audience=["coordinator"],
                data=profile.model_dump(mode="json", include={"id", "lat", "lng", "is_available"}),
            ),
        )
    return LocationSaved(**profile.model_dump(), location_saved=saved)
