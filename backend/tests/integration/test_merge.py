"""Folding duplicate reports together, and taking a request back out."""

import json

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.jwt import create_access_token
from app.config import Settings
from app.db.models import AuditEvent, HelpRequest, RequestCluster, RequestStatus, UserRole
from app.realtime.pubsub import CHANNEL
from app.resources import Resources
from tests import factories

S = RequestStatus


@pytest.fixture
async def headers(db: AsyncSession, settings: Settings) -> dict[str, str]:
    coordinator = await factories.make_user(db, UserRole.COORDINATOR, name="Meena")
    await db.commit()
    return {"Authorization": f"Bearer {create_access_token(coordinator.id, settings)}"}


async def _cluster_of_three(db: AsyncSession) -> tuple[RequestCluster, list[HelpRequest]]:
    vector = [1.0] + [0.0] * 383
    near = [0.9, 0.43589] + [0.0] * 382
    primary = await factories.make_request(
        db, people_count=3, vulnerable=["elderly"], embedding=vector, summary_en="Elderly stuck"
    )
    second = await factories.make_request(
        db,
        status=S.NEEDS_REVIEW,
        is_primary=False,
        people_count=5,
        vulnerable=["child"],
        embedding=near,
        review_reasons=["possible_duplicate"],
    )
    third = await factories.make_request(
        db,
        status=S.NEEDS_REVIEW,
        is_primary=False,
        people_count=None,
        vulnerable=[],
        embedding=vector,
        review_reasons=["possible_duplicate"],
    )
    cluster = await factories.make_cluster(db, primary_request_id=primary.id, member_count=3)
    for request in (primary, second, third):
        request.cluster_id = cluster.id
    await db.commit()
    return cluster, [primary, second, third]


async def test_the_cluster_lists_members_with_their_similarity_to_the_primary(
    client: httpx.AsyncClient, db: AsyncSession, headers: dict[str, str]
) -> None:
    _, [primary, second, third] = await _cluster_of_three(db)
    detail = (await client.get(f"/api/v1/requests/{second.id}", headers=headers)).json()
    members = {m["id"]: m for m in detail["cluster"]}
    assert detail["cluster"][0]["id"] == str(primary.id)  # the primary comes first
    assert members[str(primary.id)]["similarity"] == pytest.approx(1.0)
    assert members[str(second.id)]["similarity"] == pytest.approx(0.9, abs=0.001)
    assert members[str(third.id)]["people_count"] is None
    assert members[str(second.id)]["vulnerable"] == ["child"]
    assert members[str(second.id)]["lat"] is not None


async def test_merging_combines_people_and_vulnerable_and_audits_both_sides(
    client: httpx.AsyncClient, db: AsyncSession, headers: dict[str, str], app_resources: Resources
) -> None:
    cluster, [primary, second, _] = await _cluster_of_three(db)
    pubsub = app_resources.redis.pubsub()
    await pubsub.subscribe(CHANNEL)

    response = await client.post(
        f"/api/v1/requests/{second.id}/merge",
        json={"target_cluster_id": str(cluster.id), "note": "same house"},
        headers=headers,
    )

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "merged"
    await db.refresh(second)
    await db.refresh(primary)
    assert (second.status, second.is_primary, second.cluster_id) == (S.MERGED, False, cluster.id)
    assert primary.people_count == 5  # the larger report
    assert primary.vulnerable == ["child", "elderly"]
    assert primary.version == 2

    entries = {(e.entity_id, e.action): e for e in await db.scalars(select(AuditEvent))}
    merged = entries[(second.id, "merged")]
    assert merged.after is not None and merged.after["note"] == "same house"
    absorbed = entries[(primary.id, "absorbed_duplicate")]
    assert absorbed.before == {"people_count": 3, "vulnerable": ["elderly"]}
    assert absorbed.after is not None
    assert absorbed.after["people_count"] == 5
    assert "people 3 to 5" in absorbed.after["note"]

    seen = []
    for _ in range(10):
        message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=0.3)
        if message:
            seen.append(json.loads(message["data"])["data"]["id"])
    await pubsub.aclose()
    assert {str(second.id), str(primary.id)} <= set(seen)


async def test_a_merged_request_cannot_be_claimed_or_edited(
    client: httpx.AsyncClient, db: AsyncSession, headers: dict[str, str]
) -> None:
    cluster, [_, second, _] = await _cluster_of_three(db)
    await client.post(
        f"/api/v1/requests/{second.id}/merge",
        json={"target_cluster_id": str(cluster.id)},
        headers=headers,
    )
    await db.refresh(second)
    edit = await client.patch(
        f"/api/v1/requests/{second.id}",
        json={"version": second.version, "people_count": 9},
        headers=headers,
    )
    assert edit.status_code == 409


async def test_the_primary_cannot_be_merged_into_its_own_cluster(
    client: httpx.AsyncClient, db: AsyncSession, headers: dict[str, str]
) -> None:
    cluster, [primary, _, _] = await _cluster_of_three(db)
    response = await client.post(
        f"/api/v1/requests/{primary.id}/merge",
        json={"target_cluster_id": str(cluster.id)},
        headers=headers,
    )
    assert response.status_code == 409


async def test_a_request_somebody_holds_cannot_be_merged(
    client: httpx.AsyncClient, db: AsyncSession, headers: dict[str, str]
) -> None:
    cluster, [_, second, _] = await _cluster_of_three(db)
    volunteer = await factories.make_volunteer(db)
    second.status = S.CLAIMED
    second.claimed_by = volunteer.id
    await db.commit()
    response = await client.post(
        f"/api/v1/requests/{second.id}/merge",
        json={"target_cluster_id": str(cluster.id)},
        headers=headers,
    )
    assert response.status_code == 409


async def test_nothing_joins_a_primary_that_is_finished(
    client: httpx.AsyncClient, db: AsyncSession, headers: dict[str, str]
) -> None:
    cluster, [primary, second, _] = await _cluster_of_three(db)
    primary.status = S.RESOLVED
    await db.commit()
    response = await client.post(
        f"/api/v1/requests/{second.id}/merge",
        json={"target_cluster_id": str(cluster.id)},
        headers=headers,
    )
    assert response.status_code == 409


async def test_an_unknown_cluster_is_not_found(
    client: httpx.AsyncClient, db: AsyncSession, headers: dict[str, str]
) -> None:
    _, [_, second, _] = await _cluster_of_three(db)
    response = await client.post(
        f"/api/v1/requests/{second.id}/merge",
        json={"target_cluster_id": "00000000-0000-0000-0000-000000000000"},
        headers=headers,
    )
    assert response.status_code == 404


async def test_a_stale_version_is_refused(
    client: httpx.AsyncClient, db: AsyncSession, headers: dict[str, str]
) -> None:
    cluster, [_, second, _] = await _cluster_of_three(db)
    response = await client.post(
        f"/api/v1/requests/{second.id}/merge",
        json={"target_cluster_id": str(cluster.id), "version": second.version + 5},
        headers=headers,
    )
    assert response.status_code == 409


async def test_a_volunteer_cannot_merge(
    client: httpx.AsyncClient, db: AsyncSession, settings: Settings
) -> None:
    cluster, [_, second, _] = await _cluster_of_three(db)
    volunteer = await factories.make_volunteer(db)
    await db.commit()
    token = create_access_token(volunteer.id, settings)
    response = await client.post(
        f"/api/v1/requests/{second.id}/merge",
        json={"target_cluster_id": str(cluster.id)},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 403


async def test_not_a_duplicate_stands_the_request_alone_again(
    client: httpx.AsyncClient, db: AsyncSession, headers: dict[str, str]
) -> None:
    cluster, [_, second, third] = await _cluster_of_three(db)
    response = await client.post(f"/api/v1/requests/{second.id}/not-duplicate", headers=headers)
    assert response.status_code == 200, response.text
    for request in (second, cluster):
        await db.refresh(request)
    assert (second.cluster_id, second.is_primary) == (None, True)
    assert second.status is S.NEEDS_REVIEW
    assert second.review_reasons == []
    assert cluster.member_count == 2
    entry = await db.scalar(select(AuditEvent).where(AuditEvent.action == "not_duplicate"))
    assert entry is not None and entry.entity_id == second.id
    await db.refresh(third)
    assert third.cluster_id == cluster.id


async def test_a_cluster_of_one_is_dissolved(
    client: httpx.AsyncClient, db: AsyncSession, headers: dict[str, str]
) -> None:
    cluster, [primary, second, third] = await _cluster_of_three(db)
    cluster_id = cluster.id
    await client.post(f"/api/v1/requests/{second.id}/not-duplicate", headers=headers)
    await client.post(f"/api/v1/requests/{third.id}/not-duplicate", headers=headers)
    db.expire_all()
    assert await db.get(RequestCluster, cluster_id) is None
    await db.refresh(primary)
    assert primary.cluster_id is None and primary.is_primary


async def test_the_primary_is_not_a_duplicate(
    client: httpx.AsyncClient, db: AsyncSession, headers: dict[str, str]
) -> None:
    _, [primary, _, _] = await _cluster_of_three(db)
    response = await client.post(f"/api/v1/requests/{primary.id}/not-duplicate", headers=headers)
    assert response.status_code == 409


async def test_a_request_outside_any_cluster_has_nothing_to_leave(
    client: httpx.AsyncClient, db: AsyncSession, headers: dict[str, str]
) -> None:
    alone = await factories.make_request(db)
    await db.commit()
    response = await client.post(f"/api/v1/requests/{alone.id}/not-duplicate", headers=headers)
    assert response.status_code == 409


async def test_a_mistaken_merge_can_be_undone(
    client: httpx.AsyncClient, db: AsyncSession, headers: dict[str, str]
) -> None:
    cluster, [_, second, _] = await _cluster_of_three(db)
    await client.post(
        f"/api/v1/requests/{second.id}/merge",
        json={"target_cluster_id": str(cluster.id)},
        headers=headers,
    )
    response = await client.post(f"/api/v1/requests/{second.id}/not-duplicate", headers=headers)
    assert response.status_code == 200, response.text
    await db.refresh(second)
    assert (second.status, second.is_primary, second.cluster_id) == (S.NEEDS_REVIEW, True, None)
    unmerged = await db.scalar(select(AuditEvent).where(AuditEvent.action == "unmerged"))
    assert unmerged is not None


async def test_merging_into_another_cluster_moves_the_request(
    client: httpx.AsyncClient, db: AsyncSession, headers: dict[str, str]
) -> None:
    cluster, [_, second, _] = await _cluster_of_three(db)
    other_primary = await factories.make_request(db, people_count=1)
    other = await factories.make_cluster(db, primary_request_id=other_primary.id, member_count=1)
    other_primary.cluster_id = other.id
    await db.commit()
    other_id = other.id

    response = await client.post(
        f"/api/v1/requests/{second.id}/merge",
        json={"target_cluster_id": str(other_id)},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    for entity in (cluster, other, second):
        await db.refresh(entity)
    assert second.cluster_id == other_id
    assert other.member_count == 2
    assert cluster.member_count == 2
