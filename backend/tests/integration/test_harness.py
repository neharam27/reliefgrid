"""The test containers, factories and geography helper behave as the other tests assume."""

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db.geo import make_point
from app.db.models import HelpRequest, ReliefCamp, User, VolunteerProfile
from app.main import create_app
from tests import factories

CHENNAI_CENTRAL = (13.0827, 80.2707)


async def test_readyz_all_dependencies_up_returns_ready(client: httpx.AsyncClient) -> None:
    response = await client.get("/readyz")
    assert response.status_code == 200
    assert response.json()["checks"] == {"database": "ok", "redis": "ok", "queue": "ok"}


async def test_readyz_redis_down_returns_503_without_connection_details(
    settings: Settings,
) -> None:
    broken: FastAPI = create_app(settings.model_copy(update={"redis_url": "redis://127.0.0.1:1/0"}))
    transport = httpx.ASGITransport(app=broken)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        response = await http.get("/readyz")
    await broken.state.resources.close()

    assert response.status_code == 503
    assert response.json()["checks"]["redis"] == "failed"
    assert response.json()["checks"]["database"] == "ok"
    assert "127.0.0.1" not in response.text


async def test_factories_create_linked_rows(db: AsyncSession) -> None:
    await factories.make_volunteer(db, capabilities=["boat"])
    await factories.make_request(db)
    await factories.make_camp(db)
    await db.commit()

    for model in (User, VolunteerProfile, HelpRequest, ReliefCamp):
        assert await db.scalar(select(func.count()).select_from(model)) == 1


async def test_make_point_velachery_lands_in_chennai(db: AsyncSession) -> None:
    meters = await db.scalar(
        select(
            func.ST_Distance(
                make_point(*factories.VELACHERY), func.ST_GeogFromWKB(make_point(*CHENNAI_CENTRAL))
            )
        )
    )
    # About 12.6 km. Swapped coordinates would be thousands of kilometres out.
    assert meters is not None
    assert 10_000 < meters < 15_000


def test_make_point_swapped_arguments_are_rejected() -> None:
    with pytest.raises(ValueError, match="out of range"):
        make_point(120.0, 13.0)
