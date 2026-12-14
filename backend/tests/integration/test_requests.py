"""Searching, reading and changing requests: who sees what, and what each change records."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.jwt import create_access_token
from app.config import Settings
from app.db.models import (
    AuditEvent,
    HelpRequest,
    ProcessingStatus,
    RawMessage,
    RequestStatus,
    UrgencyLevel,
    User,
    UserRole,
)
from app.resources import Resources
from tests import factories
from worker.main import Worker

S = RequestStatus
U = UrgencyLevel
TAMBARAM = (12.9249, 80.1000)


@dataclass
class Person:
    user: User
    headers: dict[str, str]


@dataclass
class Cast:
    coordinator: Person
    volunteer: Person
    other: Person


@pytest.fixture
async def people(db: AsyncSession, settings: Settings) -> Cast:
    async def person(user: User) -> Person:
        token = create_access_token(user.id, settings)
        return Person(user, {"Authorization": f"Bearer {token}"})

    coordinator = await factories.make_user(db, UserRole.COORDINATOR, name="Meena")
    volunteer = await factories.make_volunteer(db, name="Arun")
    other = await factories.make_volunteer(db, name="Kavya")
    await db.commit()
    return Cast(await person(coordinator), await person(volunteer), await person(other))


async def _add(db: AsyncSession, **values: Any) -> HelpRequest:
    request = await factories.make_request(db, **values)
    await db.commit()
    return request


def _url(request: HelpRequest | uuid.UUID, action: str = "") -> str:
    request_id = request.id if isinstance(request, HelpRequest) else request
    return f"/api/v1/requests/{request_id}" + (f"/{action}" if action else "")


async def _actions(db: AsyncSession, request: HelpRequest) -> list[str]:
    events = await db.scalars(
        select(AuditEvent)
        .where(AuditEvent.entity_id == request.id)
        .order_by(AuditEvent.created_at, AuditEvent.id)
    )
    return [event.action for event in events]


# --- Searching ---


async def test_list_filters_by_each_field(
    client: httpx.AsyncClient, db: AsyncSession, people: Cast
) -> None:
    flood = await _add(
        db,
        urgency=U.CRITICAL,
        area="Velachery",
        need_types=["rescue", "medical"],
        description="Water at chest level",
    )
    food = await _add(db, status=S.NEEDS_REVIEW, location=TAMBARAM, area="Tambaram")
    old = await _add(db, location=None, created_at=datetime.now(UTC) - timedelta(days=2))
    since = (datetime.now(UTC) - timedelta(hours=1)).isoformat()

    async def found(**params: Any) -> set[str]:
        response = await client.get(
            "/api/v1/requests", params=params, headers=people.coordinator.headers
        )
        assert response.status_code == 200, response.text
        return {item["id"] for item in response.json()["items"]}

    ids = {str(flood.id), str(food.id), str(old.id)}
    assert await found() == ids
    assert await found(status="needs_review") == {str(food.id)}
    assert await found(status=["needs_review", "open"]) == ids
    assert await found(urgency="critical") == {str(flood.id)}
    assert await found(need_type="medical") == {str(flood.id)}
    assert await found(area="velachery") == {str(flood.id)}
    assert await found(bbox="80.19,12.95,80.25,13.00") == {str(flood.id)}
    assert await found(since=since) == {str(flood.id), str(food.id)}
    assert await found(until=since) == {str(old.id)}
    assert await found(q="CHEST") == {str(flood.id)}
    assert await found(q="100%") == set()  # wildcards are searched for literally


@pytest.mark.parametrize("params", [{"bbox": "1,2,3"}, {"cursor": "nonsense"}])
async def test_list_refuses_unreadable_parameters(
    client: httpx.AsyncClient, people: Cast, params: dict[str, str]
) -> None:
    response = await client.get(
        "/api/v1/requests", params=params, headers=people.coordinator.headers
    )
    assert response.status_code == 400


async def test_list_pages_through_everything_once(
    client: httpx.AsyncClient, db: AsyncSession, people: Cast
) -> None:
    made = {str((await _add(db)).id) for _ in range(5)}
    seen: list[str] = []
    cursor = None
    for _ in range(3):
        params: dict[str, Any] = {"limit": 2} | ({"cursor": cursor} if cursor else {})
        page = (
            await client.get("/api/v1/requests", params=params, headers=people.coordinator.headers)
        ).json()
        seen += [item["id"] for item in page["items"]]
        cursor = page["next_cursor"]
    assert cursor is None
    assert sorted(seen) == sorted(made)


async def test_nearby_returns_open_requests_most_urgent_then_closest(
    client: httpx.AsyncClient, db: AsyncSession, people: Cast
) -> None:
    lat, lng = factories.VELACHERY
    near_low = await _add(db, urgency=U.LOW)
    far_critical = await _add(db, urgency=U.CRITICAL, location=(lat + 0.02, lng))
    near_critical = await _add(db, urgency=U.CRITICAL, location=(lat + 0.001, lng))
    await _add(db, status=S.NEEDS_REVIEW)
    await _add(db, status=S.CLAIMED, claimed_by=people.other.user.id)
    await _add(db, location=TAMBARAM)  # about 14 km away
    await _add(db, location=None)

    response = await client.get(
        "/api/v1/requests/nearby",
        params={"lat": lat, "lng": lng, "radius": 5000},
        headers=people.volunteer.headers,
    )
    items = response.json()
    assert [i["id"] for i in items] == [str(r.id) for r in (near_critical, far_critical, near_low)]
    assert items[1]["distance_m"] == pytest.approx(2212, rel=0.01)


async def test_nearby_radius_is_capped_at_25_km(
    client: httpx.AsyncClient, db: AsyncSession, people: Cast
) -> None:
    await _add(db, location=(13.35, 80.22))  # 41 km north
    response = await client.get(
        "/api/v1/requests/nearby",
        params={"lat": factories.VELACHERY[0], "lng": factories.VELACHERY[1], "radius": 10**9},
        headers=people.volunteer.headers,
    )
    assert response.json() == []


async def test_review_queue_puts_urgent_and_oldest_first(
    client: httpx.AsyncClient, db: AsyncSession, people: Cast
) -> None:
    newer = await _add(db, status=S.NEEDS_REVIEW)
    older = await _add(db, status=S.NEEDS_REVIEW, created_at=datetime.now(UTC) - timedelta(hours=1))
    urgent = await _add(db, status=S.NEEDS_REVIEW, urgency=U.HIGH)
    await _add(db)
    response = await client.get("/api/v1/review-queue", headers=people.coordinator.headers)
    assert [i["id"] for i in response.json()] == [str(r.id) for r in (urgent, older, newer)]


# --- Who sees what ---


async def test_phone_numbers_reach_only_the_coordinator_and_the_claimer(
    client: httpx.AsyncClient, db: AsyncSession, people: Cast
) -> None:
    request = await _add(
        db,
        contact_phone="+919000000042",
        description="Call 90000 00042 or +91-90000-00043, PIN 600042",
    )

    async def seen_by(person: Person) -> dict[str, Any]:
        response = await client.get(_url(request), headers=person.headers)
        body: dict[str, Any] = response.json()
        return body

    before = await seen_by(people.volunteer)
    assert before["contact_phone"] is None
    assert before["description"] == "Call [number hidden] or [number hidden], PIN 600042"
    assert before["history"] == []
    assert (await seen_by(people.coordinator))["contact_phone"] == "+919000000042"

    claimed = await client.post(_url(request, "claim"), headers=people.volunteer.headers)
    assert claimed.json()["contact_phone"] == "+919000000042"

    # Once someone holds it, others can no longer open it at all.
    response = await client.get(_url(request), headers=people.other.headers)
    assert response.status_code == 404


@pytest.mark.parametrize("status", [S.NEEDS_REVIEW, S.REJECTED, S.RESOLVED])
async def test_volunteer_cannot_open_a_request_that_is_not_theirs_to_see(
    client: httpx.AsyncClient, db: AsyncSession, people: Cast, status: RequestStatus
) -> None:
    request = await _add(db, status=status)
    response = await client.get(_url(request), headers=people.volunteer.headers)
    assert response.status_code == 404


async def test_detail_shows_coordinators_the_cluster_and_history(
    client: httpx.AsyncClient, db: AsyncSession, people: Cast
) -> None:
    cluster = await factories.make_cluster(db)
    primary = await _add(db, cluster_id=cluster.id)
    await _add(db, status=S.MERGED, cluster_id=cluster.id, is_primary=False)
    await client.post(_url(primary, "claim"), headers=people.volunteer.headers)

    body = (await client.get(_url(primary), headers=people.coordinator.headers)).json()
    assert [member["is_primary"] for member in body["cluster"]] == [True, False]
    assert body["claimed_by_name"] == "Arun"
    [entry] = body["history"]
    assert (entry["action"], entry["actor_name"]) == ("claimed", "Arun")
    assert entry["after"]["status"] == "claimed"


# --- Claiming ---


async def test_claim_second_volunteer_is_told_who_has_it_but_not_their_number(
    client: httpx.AsyncClient, db: AsyncSession, people: Cast
) -> None:
    request = await _add(db)
    await client.post(_url(request, "claim"), headers=people.volunteer.headers)
    response = await client.post(_url(request, "claim"), headers=people.other.headers)
    assert response.status_code == 409
    assert response.json()["type"] == "claim-conflict"
    assert response.json()["claimed_by_name"] == "Arun"
    assert str(people.volunteer.user.phone) not in response.text


async def test_claim_repeated_by_the_same_volunteer_succeeds_once_in_the_log(
    client: httpx.AsyncClient, db: AsyncSession, people: Cast
) -> None:
    request = await _add(db)
    first = await client.post(_url(request, "claim"), headers=people.volunteer.headers)
    again = await client.post(_url(request, "claim"), headers=people.volunteer.headers)
    assert (first.status_code, again.status_code) == (200, 200)
    assert first.json()["version"] == again.json()["version"] == 2
    assert await _actions(db, request) == ["claimed"]


@pytest.mark.parametrize("status", [S.NEEDS_REVIEW, S.REJECTED, S.RESOLVED, S.MERGED])
async def test_claim_refused_unless_open(
    client: httpx.AsyncClient, db: AsyncSession, people: Cast, status: RequestStatus
) -> None:
    request = await _add(db, status=status)
    response = await client.post(_url(request, "claim"), headers=people.volunteer.headers)
    assert response.status_code == 409


async def test_claim_unknown_request_is_not_found(client: httpx.AsyncClient, people: Cast) -> None:
    response = await client.post(_url(uuid.uuid4(), "claim"), headers=people.volunteer.headers)
    assert response.status_code == 404


# --- Progress and coordinator actions ---


async def test_volunteer_takes_a_task_from_claim_to_resolved(
    client: httpx.AsyncClient, db: AsyncSession, people: Cast
) -> None:
    request = await _add(db, trace_id="journey-42")
    headers = people.volunteer.headers
    await client.post(_url(request, "claim"), headers=headers)
    for status in ("en_route", "on_site", "resolved"):
        response = await client.post(
            _url(request, "status"), json={"status": status, "note": "ok"}, headers=headers
        )
        assert response.status_code == 200, response.text
    assert response.json()["resolved_at"] is not None
    assert await _actions(db, request) == ["claimed", *["status_changed"] * 3]
    traces = set(await db.scalars(select(AuditEvent.trace_id)))
    assert traces == {"journey-42"}


@pytest.mark.parametrize("status", ["resolved", "on_site"])
async def test_status_cannot_skip_steps(
    client: httpx.AsyncClient, db: AsyncSession, people: Cast, status: str
) -> None:
    request = await _add(db, status=S.CLAIMED, claimed_by=people.volunteer.user.id)
    response = await client.post(
        _url(request, "status"), json={"status": status}, headers=people.volunteer.headers
    )
    assert response.status_code == 409
    assert response.json()["type"] == "invalid-transition"


@pytest.mark.parametrize("status", ["claimed", "rejected", "merged", "needs_review"])
async def test_status_route_refuses_changes_that_have_their_own_route(
    client: httpx.AsyncClient, db: AsyncSession, people: Cast, status: str
) -> None:
    request = await _add(db)
    response = await client.post(
        _url(request, "status"), json={"status": status}, headers=people.coordinator.headers
    )
    assert response.status_code == 409


async def test_only_the_claimer_may_report_progress_or_release(
    client: httpx.AsyncClient, db: AsyncSession, people: Cast
) -> None:
    request = await _add(db, status=S.CLAIMED, claimed_by=people.volunteer.user.id)
    progress = await client.post(
        _url(request, "status"), json={"status": "en_route"}, headers=people.other.headers
    )
    release = await client.post(_url(request, "unclaim"), headers=people.other.headers)
    assert (progress.status_code, release.status_code) == (403, 403)


async def test_unclaim_returns_the_task_to_the_pool(
    client: httpx.AsyncClient, db: AsyncSession, people: Cast
) -> None:
    request = await _add(db, contact_phone="+919000000042")
    await client.post(_url(request, "claim"), headers=people.volunteer.headers)
    response = await client.post(_url(request, "unclaim"), headers=people.volunteer.headers)
    body = response.json()
    assert (body["status"], body["claimed_by"], body["contact_phone"]) == ("open", None, None)
    taken = await client.post(_url(request, "claim"), headers=people.other.headers)
    assert taken.status_code == 200


async def test_unreachable_can_be_reopened_only_by_a_coordinator(
    client: httpx.AsyncClient, db: AsyncSession, people: Cast
) -> None:
    request = await _add(db, status=S.UNREACHABLE, claimed_by=people.volunteer.user.id)
    reopen = {"status": "open"}
    refused = await client.post(
        _url(request, "status"), json=reopen, headers=people.volunteer.headers
    )
    allowed = await client.post(
        _url(request, "status"), json=reopen, headers=people.coordinator.headers
    )
    assert (refused.status_code, allowed.status_code) == (403, 200)


async def test_approve_publishes_and_reject_closes(
    client: httpx.AsyncClient, db: AsyncSession, people: Cast
) -> None:
    good = await _add(db, status=S.NEEDS_REVIEW)
    spam = await _add(db, status=S.NEEDS_REVIEW)
    headers = people.coordinator.headers
    approved = await client.post(_url(good, "approve"), headers=headers)
    rejected = await client.post(_url(spam, "reject"), json={"note": "test"}, headers=headers)
    assert approved.json()["status"] == "open"
    assert rejected.json()["status"] == "rejected"
    again = await client.post(_url(good, "approve"), headers=headers)
    assert again.status_code == 409
    assert await _actions(db, good) == ["approved"]


async def test_approve_needs_a_location_so_volunteers_can_find_the_task(
    client: httpx.AsyncClient, db: AsyncSession, people: Cast
) -> None:
    request = await _add(db, status=S.NEEDS_REVIEW, location=None)
    headers = people.coordinator.headers
    refused = await client.post(_url(request, "approve"), headers=headers)
    assert refused.status_code == 409
    assert refused.json()["type"] == "location-required"
    assert await _actions(db, request) == []

    lat, lng = factories.VELACHERY
    await client.patch(_url(request), json={"version": 1, "lat": lat, "lng": lng}, headers=headers)
    assert (await client.post(_url(request, "approve"), headers=headers)).status_code == 200
    near = await client.get(
        "/api/v1/requests/nearby",
        params={"lat": lat, "lng": lng},
        headers=people.volunteer.headers,
    )
    assert [item["id"] for item in near.json()] == [str(request.id)]


async def test_a_request_without_a_location_can_still_be_rejected(
    client: httpx.AsyncClient, db: AsyncSession, people: Cast
) -> None:
    request = await _add(db, status=S.NEEDS_REVIEW, location=None)
    response = await client.post(_url(request, "reject"), headers=people.coordinator.headers)
    assert response.status_code == 200


async def test_approve_cannot_reopen_an_unreachable_request(
    client: httpx.AsyncClient, db: AsyncSession, people: Cast
) -> None:
    request = await _add(db, status=S.UNREACHABLE)
    response = await client.post(_url(request, "approve"), headers=people.coordinator.headers)
    assert response.status_code == 409


async def test_patch_changes_only_what_was_sent_and_records_the_difference(
    client: httpx.AsyncClient, db: AsyncSession, people: Cast
) -> None:
    request = await _add(db, status=S.NEEDS_REVIEW, location=None, review_reasons=["no_location"])
    response = await client.patch(
        _url(request),
        json={"version": 1, "urgency": "critical", "lat": 12.9815, "lng": 80.218},
        headers=people.coordinator.headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["urgency"], body["area"], body["version"]) == ("critical", "Velachery", 2)
    assert body["urgency_reasons"][-1] == "Set by coordinator"
    assert body["review_reasons"] == []
    assert body["need_types"] == ["food"]

    event = await db.scalar(select(AuditEvent))
    assert event is not None
    assert event.before is not None and event.after is not None
    assert event.before["urgency"] == "medium"
    assert set(event.after) == {"urgency", "urgency_reasons", "lat", "lng", "area"}


async def test_patch_with_a_stale_version_returns_the_current_request(
    client: httpx.AsyncClient, db: AsyncSession, people: Cast
) -> None:
    request = await _add(db, contact_phone="+919000000042")
    headers = people.coordinator.headers
    await client.patch(_url(request), json={"version": 1, "people_count": 3}, headers=headers)
    response = await client.patch(
        _url(request), json={"version": 1, "people_count": 9}, headers=headers
    )
    assert response.status_code == 409
    assert response.json()["type"] == "version-conflict"
    assert response.json()["current"]["people_count"] == 3
    assert "9000000042" not in response.text


async def test_patch_that_changes_nothing_leaves_the_version(
    client: httpx.AsyncClient, db: AsyncSession, people: Cast
) -> None:
    request = await _add(db)
    response = await client.patch(
        _url(request), json={"version": 1}, headers=people.coordinator.headers
    )
    assert response.json()["version"] == 1
    assert await _actions(db, request) == []


@pytest.mark.parametrize(
    "body", [{"version": 1, "lat": 12.9}, {"version": 1, "urgency": None}, {"urgency": "low"}]
)
async def test_patch_refuses_incomplete_changes(
    client: httpx.AsyncClient, db: AsyncSession, people: Cast, body: dict[str, Any]
) -> None:
    request = await _add(db)
    response = await client.patch(_url(request), json=body, headers=people.coordinator.headers)
    assert response.status_code == 422


async def test_assign_moves_a_task_from_one_volunteer_to_another(
    client: httpx.AsyncClient, db: AsyncSession, people: Cast
) -> None:
    request = await _add(db)
    await client.post(_url(request, "claim"), headers=people.volunteer.headers)
    response = await client.post(
        _url(request, "assign"),
        json={"volunteer_id": str(people.other.user.id)},
        headers=people.coordinator.headers,
    )
    assert response.json()["claimed_by"] == str(people.other.user.id)
    assert await _actions(db, request) == ["claimed", "released", "assigned"]


async def test_assign_needs_an_active_volunteer(
    client: httpx.AsyncClient, db: AsyncSession, people: Cast
) -> None:
    request = await _add(db)
    response = await client.post(
        _url(request, "assign"),
        json={"volunteer_id": str(people.coordinator.user.id)},
        headers=people.coordinator.headers,
    )
    assert response.status_code == 404


# --- Failed messages ---


async def test_failed_message_is_listed_and_can_be_retried(
    app_resources: Resources,
    client: httpx.AsyncClient,
    db: AsyncSession,
    people: Cast,
) -> None:
    message = await factories.make_raw_message(
        db,
        processing_status=ProcessingStatus.FAILED,
        attempts=5,
        last_error="ValueError: boom",
    )
    await db.commit()
    headers = people.coordinator.headers

    [listed] = (await client.get("/api/v1/admin/failed-messages", headers=headers)).json()
    assert (listed["id"], listed["attempts"]) == (str(message.id), 5)

    url = f"/api/v1/admin/failed-messages/{message.id}/retry"
    assert (await client.post(url, headers=headers)).status_code == 202
    assert (await client.post(url, headers=headers)).status_code == 409
    await Worker(app_resources).run_once()

    stored = await db.get(RawMessage, message.id, populate_existing=True)
    assert stored is not None
    assert (stored.processing_status, stored.attempts) == (ProcessingStatus.PROCESSED, 1)
    assert (await client.get("/api/v1/admin/failed-messages", headers=headers)).json() == []


async def test_retry_of_an_unknown_message_is_not_found(
    client: httpx.AsyncClient, people: Cast
) -> None:
    response = await client.post(
        f"/api/v1/admin/failed-messages/{uuid.uuid4()}/retry", headers=people.coordinator.headers
    )
    assert response.status_code == 404
