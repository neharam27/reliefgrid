"""Open to everyone. Nothing here may contain personal data."""

from typing import Annotated

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel

from ai.geocoding.gazetteer import search_places
from app.dependencies import ResourcesDep, SessionDep
from app.public.status import PublicStatus, public_status

router = APIRouter(prefix="/public", tags=["public"])

# Seeded by scripts/seed.py. Listed so the login page can offer them in demo mode.
_DEMO_ACCOUNTS = (
    ("coord@demo", "Coordinator"),
    ("boat@demo", "Volunteer with a boat"),
    ("van@demo", "Volunteer with a van"),
    ("walk@demo", "Volunteer on foot"),
    ("camp@demo", "Camp manager"),
    ("admin@demo", "Admin"),
)


class DemoAccount(BaseModel):
    login: str
    label: str


class PublicConfig(BaseModel):
    demo_mode: bool
    demo_password: str | None
    demo_accounts: list[DemoAccount]


class PlaceOut(BaseModel):
    name: str
    lat: float
    lng: float
    type: str


@router.get("/config", summary="What the web app needs before anyone signs in")
async def config(resources: ResourcesDep) -> PublicConfig:
    settings = resources.settings
    if not settings.demo_mode:
        return PublicConfig(demo_mode=False, demo_password=None, demo_accounts=[])
    # The demo password is documented in the README and works only in demo mode.
    return PublicConfig(
        demo_mode=True,
        demo_password=settings.demo_password.get_secret_value(),
        demo_accounts=[DemoAccount(login=login, label=label) for login, label in _DEMO_ACCOUNTS],
    )


@router.get("/places", summary="Suggest Chennai places for an address")
async def places(
    q: Annotated[str, Query(min_length=2, max_length=100, examples=["vela"])],
) -> list[PlaceOut]:
    return [
        PlaceOut(name=place.name, lat=place.lat, lng=place.lng, type=place.type)
        for place in search_places(q)
    ]


@router.get("/status", summary="Open requests by area and where camps have space")
async def status(session: SessionDep, response: Response) -> PublicStatus:
    """For the public status page. Counts only: no names, phones, messages or request ids."""
    response.headers["Cache-Control"] = "public, max-age=10"
    return await public_status(session)
