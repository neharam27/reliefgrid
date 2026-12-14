"""Camps, volunteers, statistics and the public lookups behind the dashboard."""

from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db.models import (
    CampInventory,
    ProcessingStatus,
    RequestStatus,
    UrgencyLevel,
    UserRole,
)
from app.main import create_app
from tests import factories
from tests.conftest import RoleHeaders

S = RequestStatus


def _ago(**duration: float) -> datetime:
    return datetime.now(UTC) - timedelta(**duration)


async def test_camps_report_free_space_position_and_low_stock(
    client: httpx.AsyncClient, db: AsyncSession, as_role: RoleHeaders
) -> None:
    camp = await factories.make_camp(db, capacity=100, occupancy=70)
    db.add_all(
        [
            CampInventory(camp_id=camp.id, item="water", quantity=5, low_threshold=10),
            CampInventory(camp_id=camp.id, item="food", quantity=50, low_threshold=10),
        ]
    )
    await db.commit()
    headers = await as_role(UserRole.VOLUNTEER)
    [listed] = (await client.get("/api/v1/camps", headers=headers)).json()
    assert (listed["free"], listed["low_items"]) == (30, ["water"])
    assert (listed["lat"], listed["lng"]) == pytest.approx(factories.VELACHERY, abs=1e-6)


async def test_volunteers_are_listed_nearest_first_with_their_workload(
    client: httpx.AsyncClient, db: AsyncSession, as_role: RoleHeaders
) -> None:
    lat, lng = factories.VELACHERY
    far = await factories.make_volunteer(db, name="Far", location=(lat + 0.05, lng))
    near = await factories.make_volunteer(db, name="Near")
    await factories.make_volunteer(db, name="Gone", is_active=False)
    await factories.make_request(db, status=S.EN_ROUTE, claimed_by=near.id)
    await factories.make_request(db, status=S.RESOLVED, claimed_by=near.id)
    await db.commit()
    headers = await as_role(UserRole.COORDINATOR)

    response = await client.get(
        "/api/v1/volunteers/active", params={"lat": lat, "lng": lng}, headers=headers
    )
    listed = response.json()
    assert [v["id"] for v in listed] == [str(near.id), str(far.id)]
    assert [v["active_tasks"] for v in listed] == [1, 0]
    assert listed[1]["distance_m"] == pytest.approx(5530, rel=0.02)
    everyone = (await client.get("/api/v1/volunteers/active", headers=headers)).json()
    assert [(v["name"], v["distance_m"]) for v in everyone] == [("Far", None), ("Near", None)]


async def test_overview_counts_match_the_data(
    client: httpx.AsyncClient, db: AsyncSession, as_role: RoleHeaders
) -> None:
    volunteer = await factories.make_volunteer(db)
    await factories.make_request(db, status=S.OPEN, urgency=UrgencyLevel.CRITICAL, area="Velachery")
    await factories.make_request(db, status=S.NEEDS_REVIEW, area="Velachery")
    for minutes in (2, 10, 45):
        await factories.make_request(
            db,
            status=S.CLAIMED,
            claimed_by=volunteer.id,
            created_at=_ago(minutes=60),
            claimed_at=_ago(minutes=60 - minutes),
            area="Adyar",
        )
    await factories.make_raw_message(db, processing_status=ProcessingStatus.FAILED)
    await factories.make_raw_message(db)
    await factories.make_camp(db, capacity=50, occupancy=20)
    await db.commit()
    headers = await as_role(UserRole.COORDINATOR)

    body = (await client.get("/api/v1/stats/overview", headers=headers)).json()
    counters = body["counters"]
    assert (counters["open"], counters["needs_review"], counters["in_progress"]) == (1, 1, 3)
    assert counters["critical_waiting"] == 1
    assert (counters["queue_depth"], counters["failed_messages"]) == (1, 1)
    assert counters["median_time_to_claim_seconds"] == pytest.approx(600, abs=5)
    assert len(body["hourly"]) == 24
    assert sum(hour["created"] for hour in body["hourly"]) == 5
    assert sum(hour["claimed"] for hour in body["hourly"]) == 3
    assert [b["count"] for b in body["time_to_claim"]] == [1, 1, 0, 1, 0]
    assert body["by_area"][0] == {"area": "Velachery", "waiting": 2, "total": 2}
    assert (body["volunteers_available"], body["camp_free_beds"]) == (1, 30)


async def test_overview_of_an_empty_system_is_all_zeroes(
    client: httpx.AsyncClient, as_role: RoleHeaders
) -> None:
    headers = await as_role(UserRole.COORDINATOR)
    body = (await client.get("/api/v1/stats/overview", headers=headers)).json()
    assert body["counters"]["median_time_to_claim_seconds"] is None
    assert body["camp_free_beds"] == 0


@pytest.mark.parametrize(
    ("query", "first"), [("vela", "Velachery"), ("வேள", "Velachery"), ("t.nagar", "T Nagar")]
)
async def test_places_suggests_from_the_gazetteer(
    client: httpx.AsyncClient, query: str, first: str
) -> None:
    found = (await client.get("/api/v1/public/places", params={"q": query})).json()
    assert found[0]["name"] == first
    assert len(found) <= 8


async def test_config_offers_demo_logins_only_in_demo_mode(
    client: httpx.AsyncClient, settings: Settings
) -> None:
    demo = (await client.get("/api/v1/public/config")).json()
    assert demo["demo_mode"] is True
    assert "coord@demo" in [account["login"] for account in demo["demo_accounts"]]

    app = create_app(settings.model_copy(update={"demo_mode": False}))
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        real = (await http.get("/api/v1/public/config")).json()
    await app.state.resources.close()
    assert real == {"demo_mode": False, "demo_password": None, "demo_accounts": []}
