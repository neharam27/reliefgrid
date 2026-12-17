"""The demo data is complete, self-consistent and safe to load twice."""

from collections import Counter

import httpx
import pytest
from geoalchemy2 import Geometry
from sqlalchemy import cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db.models import (
    AuditEvent,
    HelpRequest,
    IntakeChannel,
    ReliefCamp,
    RequestCluster,
    RequestStatus,
    User,
    UserRole,
)
from app.resources import Resources
from scripts.seed import seed
from tests import factories
from worker.pipeline import Outcome, process_message


@pytest.fixture
def resources(app_resources: Resources, clean_state: None) -> Resources:
    return app_resources


EXPECTED = {
    "organizations": 3,
    "users": 28,
    "volunteer_profiles": 25,
    "relief_camps": 20,
    "camp_inventory": 80,
    "help_requests": 40,
}


async def test_seed_twice_leaves_one_copy_of_everything(
    db: AsyncSession, settings: Settings
) -> None:
    assert await seed(db, settings) == EXPECTED
    assert await seed(db, settings) == EXPECTED
    assert await db.scalar(select(func.count()).select_from(AuditEvent)) == 40


async def test_seed_does_not_overwrite_changes(db: AsyncSession, settings: Settings) -> None:
    await seed(db, settings)
    camp = await db.scalar(select(ReliefCamp).where(ReliefCamp.name.like("Velachery%")))
    assert camp is not None
    camp.occupancy = 7
    await db.commit()

    await seed(db, settings)
    await db.refresh(camp)
    assert camp.occupancy == 7


async def test_seed_requests_are_consistent(db: AsyncSession, settings: Settings) -> None:
    await seed(db, settings)
    requests = (await db.scalars(select(HelpRequest))).all()

    assert set(Counter(r.status for r in requests)) == set(RequestStatus)
    for request in requests:
        assert request.urgency_reasons
        claimed = request.status.value in {
            "claimed",
            "en_route",
            "on_site",
            "resolved",
            "unreachable",
        }
        assert (request.claimed_by is not None) == claimed
        if request.status is RequestStatus.NEEDS_REVIEW:
            assert request.review_reasons

    clusters = (await db.scalars(select(RequestCluster))).all()
    assert len(clusters) == 2
    for cluster in clusters:
        members = [r for r in requests if r.cluster_id == cluster.id]
        assert len(members) == cluster.member_count == 2
        assert [r.id for r in members if r.is_primary] == [cluster.primary_request_id]


async def test_seed_demo_accounts_can_log_in(
    client: httpx.AsyncClient, db: AsyncSession, settings: Settings
) -> None:
    await seed(db, settings)
    roles = set((await db.scalars(select(User.role))).all())
    assert roles == set(UserRole)
    for login in ("admin@demo", "coord@demo", "camp@demo", "boat@demo", "van@demo", "walk@demo"):
        response = await client.post(
            "/api/v1/auth/login",
            json={"login": login, "password": settings.demo_password.get_secret_value()},
        )
        assert response.status_code == 200, login


async def test_seed_without_demo_mode_is_refused(db: AsyncSession, settings: Settings) -> None:
    with pytest.raises(RuntimeError, match="DEMO_MODE"):
        await seed(db, settings.model_copy(update={"demo_mode": False}))
    assert await db.scalar(select(func.count()).select_from(User)) == 0


async def test_a_new_report_of_a_demo_incident_is_recognised_as_a_duplicate(
    db: AsyncSession, settings: Settings, resources: Resources
) -> None:
    await seed(db, settings)
    await db.commit()
    seeded = list(await db.scalars(select(HelpRequest)))
    assert all(r.embedding is not None for r in seeded if not r.is_spam)
    assert all(r.ai_evidence and r.geocode_source for r in seeded if r.need_types)

    original = next(r for r in seeded if r.status is RequestStatus.OPEN and r.cluster_id is None)
    lat, lng = (
        await db.execute(
            select(
                func.ST_Y(cast(HelpRequest.location, Geometry)),
                func.ST_X(cast(HelpRequest.location, Geometry)),
            ).where(HelpRequest.id == original.id)
        )
    ).one()
    raw = await factories.make_raw_message(
        db,
        channel=IntakeChannel.WEB_FORM,
        body=original.description,
        sender_phone="+919000000999",
        form_payload={
            "phone": "+919000000999",
            "description": original.description,
            "lat": lat,
            "lng": lng,
        },
    )
    await db.commit()

    assert await process_message(resources, raw.id) is Outcome.PROCESSED

    new = await db.scalar(select(HelpRequest).where(HelpRequest.raw_message_id == raw.id))
    assert new is not None
    assert "possible_duplicate" in new.review_reasons
