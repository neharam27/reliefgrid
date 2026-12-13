"""The demo data is complete, self-consistent and safe to load twice."""

from collections import Counter

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db.models import (
    AuditEvent,
    HelpRequest,
    ReliefCamp,
    RequestCluster,
    RequestStatus,
    User,
    UserRole,
)
from scripts.seed import seed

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
