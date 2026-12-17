"""The volunteer app's offline path: what it fetches, and what happens to what it sends later."""

import asyncio
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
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
    RequestStatus,
    TaskUpdate,
    User,
    UserRole,
    VolunteerProfile,
)
from app.resources import Resources
from tests import factories

S = RequestStatus
VELACHERY = factories.VELACHERY
TAMBARAM = (12.9249, 80.1000)
JPEG = b"\xff\xd8\xff\xe0" + b"0" * 100


@dataclass
class Person:
    user: User
    headers: dict[str, str]


@dataclass
class Cast:
    coordinator: Person
    arun: Person
    kavya: Person


@pytest.fixture(autouse=True)
def uploads(app_resources: Resources, tmp_path: Path) -> Iterator[Path]:
    before = app_resources.settings
    app_resources.settings = before.model_copy(update={"upload_dir": str(tmp_path)})
    yield tmp_path
    app_resources.settings = before


@pytest.fixture
async def people(db: AsyncSession, settings: Settings) -> Cast:
    def person(user: User) -> Person:
        return Person(user, {"Authorization": f"Bearer {create_access_token(user.id, settings)}"})

    coordinator = await factories.make_user(db, UserRole.COORDINATOR, name="Meena")
    arun = await factories.make_volunteer(db, name="Arun")
    kavya = await factories.make_volunteer(db, name="Kavya")
    await db.commit()
    return Cast(person(coordinator), person(arun), person(kavya))


async def _task(db: AsyncSession, holder: Person | None = None, **values: Any) -> HelpRequest:
    if holder is not None:
        values = {"status": S.CLAIMED, "claimed_by": holder.user.id} | values
    request = await factories.make_request(db, **values)
    await db.commit()
    return request


def _item(
    request: HelpRequest | uuid.UUID, status: S, minute: int = 0, **more: Any
) -> dict[str, Any]:
    return {
        "id": str(uuid.uuid4()),
        "request_id": str(request.id if isinstance(request, HelpRequest) else request),
        "new_status": status.value,
        "client_time": (
            datetime.now(UTC) - timedelta(hours=1) + timedelta(minutes=minute)
        ).isoformat(),
    } | more


async def _send(
    client: httpx.AsyncClient, person: Person, *items: dict[str, Any]
) -> list[dict[str, Any]]:
    response = await client.post(
        "/api/v1/sync/updates", json={"items": list(items)}, headers=person.headers
    )
    assert response.status_code == 200, response.text
    results: list[dict[str, Any]] = response.json()["results"]
    return results


async def _fetch(client: httpx.AsyncClient, person: Person, **params: Any) -> dict[str, Any]:
    response = await client.get("/api/v1/sync/tasks", params=params, headers=person.headers)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


async def _fresh(db: AsyncSession, request: HelpRequest) -> HelpRequest:
    await db.refresh(request)
    return request


def _stored(folder: Path) -> list[Path]:
    return list(folder.rglob("*.jpg"))


# --- sending ---------------------------------------------------------------------------


async def test_offline_work_is_applied_in_the_order_it_was_done(
    client: httpx.AsyncClient, db: AsyncSession, people: Cast
) -> None:
    task = await _task(db, people.arun)
    # Sent in a jumble, as a queue that was retried might be.
    items = [
        _item(task, S.RESOLVED, minute=30, note="Family of three moved to the school"),
        _item(task, S.EN_ROUTE, minute=10),
        _item(task, S.ON_SITE, minute=20),
    ]

    results = await _send(client, people.arun, *items)

    assert [r["result"] for r in results] == ["applied"] * 3
    assert [r["current"]["status"] for r in results] == ["en_route", "on_site", "resolved"]
    assert (await _fresh(db, task)).status is S.RESOLVED


async def test_sending_the_same_batch_again_changes_nothing(
    client: httpx.AsyncClient, db: AsyncSession, people: Cast
) -> None:
    task = await _task(db, people.arun)
    items = [_item(task, S.EN_ROUTE, 1), _item(task, S.ON_SITE, 2)]
    await _send(client, people.arun, *items)
    version = (await _fresh(db, task)).version

    results = await _send(client, people.arun, *items)

    assert [r["result"] for r in results] == ["duplicate"] * 2
    assert [r["original_result"] for r in results] == ["applied"] * 2
    assert (await _fresh(db, task)).version == version
    assert len(list(await db.scalars(select(TaskUpdate)))) == 2
    changes = list(await db.scalars(select(AuditEvent).where(AuditEvent.entity_id == task.id)))
    assert len(changes) == 2


async def test_the_same_batch_sent_twice_at_once_is_applied_once(
    client: httpx.AsyncClient, db: AsyncSession, people: Cast
) -> None:
    task = await _task(db, people.arun)
    items = [_item(task, S.EN_ROUTE, 1), _item(task, S.ON_SITE, 2)]

    first, second = await asyncio.gather(
        _send(client, people.arun, *items), _send(client, people.arun, *items)
    )

    for one, other in zip(first, second, strict=True):
        assert sorted([one["result"], other["result"]]) == ["applied", "duplicate"]
    assert (await _fresh(db, task)).status is S.ON_SITE


async def test_a_task_given_to_someone_else_meanwhile_is_rejected(
    client: httpx.AsyncClient, db: AsyncSession, people: Cast
) -> None:
    task = await _task(db, people.arun, contact_phone="+919000000123")
    await client.post(
        f"/api/v1/requests/{task.id}/assign",
        json={"volunteer_id": str(people.kavya.user.id)},
        headers=people.coordinator.headers,
    )

    [first, second] = await _send(
        client, people.arun, _item(task, S.EN_ROUTE, 1), _item(task, S.ON_SITE, 2)
    )

    for result in (first, second):
        assert result["result"] == "rejected"
        assert "reassigned to Kavya" in result["reason"]
        assert result["current"]["status"] == "claimed"
        assert result["current"]["contact_phone"] is None  # no longer Arun's business
    assert (await _fresh(db, task)).status is S.CLAIMED


async def test_each_item_of_a_mixed_batch_gets_its_own_answer(
    client: httpx.AsyncClient, db: AsyncSession, people: Cast
) -> None:
    mine = await _task(db, people.arun)
    theirs = await _task(db, people.kavya)
    done = await _task(db, people.arun, status=S.RESOLVED)

    results = await _send(
        client,
        people.arun,
        _item(mine, S.EN_ROUTE, 1),
        _item(theirs, S.EN_ROUTE, 2),
        _item(done, S.ON_SITE, 3),
        _item(uuid.uuid4(), S.EN_ROUTE, 4),
        _item(mine, S.RESOLVED, 5),  # not from en route: the volunteer must arrive first
    )

    assert [r["result"] for r in results] == [
        "applied",
        "rejected",
        "rejected",
        "rejected",
        "rejected",
    ]
    assert "already resolved" in results[2]["reason"]
    assert results[3]["current"] is None
    assert (await _fresh(db, mine)).status is S.EN_ROUTE


async def test_the_coordinator_reads_what_was_sent_from_the_field(
    client: httpx.AsyncClient, db: AsyncSession, people: Cast
) -> None:
    task = await _task(db, people.arun)
    await _send(
        client,
        people.arun,
        _item(task, S.EN_ROUTE, 1),
        _item(task, S.EN_ROUTE, 2, note="Road is waist deep"),
    )
    url = f"/api/v1/requests/{task.id}"

    seen = (await client.get(url, headers=people.coordinator.headers)).json()["field_updates"]
    by_volunteer = (await client.get(url, headers=people.arun.headers)).json()["field_updates"]

    assert [(u["new_status"], u["note"], u["result"]) for u in seen] == [
        ("en_route", None, "applied"),
        ("en_route", "Road is waist deep", "applied"),
    ]
    assert seen[0]["volunteer_name"] == "Arun"
    assert by_volunteer == []


async def test_claiming_cannot_be_done_from_the_queue(
    client: httpx.AsyncClient, db: AsyncSession, people: Cast
) -> None:
    open_task = await _task(db)

    [result] = await _send(client, people.arun, _item(open_task, S.CLAIMED))

    assert result["result"] == "rejected"
    assert (await _fresh(db, open_task)).claimed_by is None


async def test_a_note_can_be_added_without_changing_the_status(
    client: httpx.AsyncClient, db: AsyncSession, people: Cast
) -> None:
    task = await _task(db, people.arun)

    [result] = await _send(
        client, people.arun, _item(task, S.CLAIMED, note="Road flooded, going round\x00")
    )

    assert result["result"] == "applied"
    event = await db.scalar(select(AuditEvent).where(AuditEvent.action == "field_note"))
    assert event is not None
    assert event.after == {"note": "Road flooded, going round"}


async def test_a_note_still_arrives_after_the_status_moved_on(
    client: httpx.AsyncClient, db: AsyncSession, people: Cast
) -> None:
    task = await _task(db, people.arun)
    note = _item(task, S.CLAIMED, note="Gate is locked, use the back lane", note_only=True)
    await client.post(
        f"/api/v1/requests/{task.id}/status",
        json={"status": "en_route"},
        headers=people.coordinator.headers,
    )

    [result] = await _send(client, people.arun, note)

    assert result["result"] == "applied"
    assert (await _fresh(db, task)).status is S.EN_ROUTE
    update = await db.scalar(select(TaskUpdate))
    assert update is not None
    assert (update.new_status, update.note) == (S.EN_ROUTE, "Gate is locked, use the back lane")


async def test_a_photo_cannot_be_swapped_after_it_was_sent(
    client: httpx.AsyncClient, people: Cast
) -> None:
    url = f"/api/v1/uploads/{uuid.uuid4()}"
    first = await client.put(url, content=JPEG, headers=people.arun.headers)
    await client.put(url, content=JPEG + b"changed", headers=people.arun.headers)

    stored = await client.get(first.json()["url"], headers=people.arun.headers)

    assert stored.content == JPEG
    assert stored.headers["x-content-type-options"] == "nosniff"


async def test_an_update_id_cannot_be_borrowed(
    client: httpx.AsyncClient, db: AsyncSession, people: Cast
) -> None:
    mine = await _task(db, people.arun)
    theirs = await _task(db, people.kavya)
    item = _item(mine, S.EN_ROUTE)
    await _send(client, people.arun, item)

    [result] = await _send(client, people.kavya, item | {"request_id": str(theirs.id)})

    assert result["result"] == "rejected"
    assert result["current"] is None


@pytest.mark.parametrize(
    "items",
    [
        [],
        [{"id": "x", "request_id": "y", "new_status": "en_route", "client_time": "now"}],
    ],
)
async def test_a_malformed_batch_is_refused(
    client: httpx.AsyncClient, people: Cast, items: list[dict[str, Any]]
) -> None:
    response = await client.post(
        "/api/v1/sync/updates", json={"items": items}, headers=people.arun.headers
    )
    assert response.status_code == 422


async def test_a_batch_is_at_most_a_hundred(client: httpx.AsyncClient, people: Cast) -> None:
    items = [_item(uuid.uuid4(), S.EN_ROUTE) for _ in range(101)]
    response = await client.post(
        "/api/v1/sync/updates", json={"items": items}, headers=people.arun.headers
    )
    assert response.status_code == 422


# --- fetching --------------------------------------------------------------------------


async def test_the_phone_gets_its_own_tasks_and_the_open_ones_nearby(
    client: httpx.AsyncClient, db: AsyncSession, people: Cast
) -> None:
    far_but_mine = await _task(db, people.arun, location=TAMBARAM, contact_phone="+919000000001")
    nearby = await _task(db, contact_phone="+919000000002")
    await _task(db, location=TAMBARAM)  # open but far
    await _task(db, people.kavya)  # someone else's
    await _task(db, status=S.NEEDS_REVIEW)  # not for volunteers yet

    body = await _fetch(client, people.arun)

    found = {t["id"]: t for t in body["tasks"]}
    assert set(found) == {str(far_but_mine.id), str(nearby.id)}
    assert found[str(far_but_mine.id)]["contact_phone"] == "+919000000001"
    assert found[str(nearby.id)]["contact_phone"] is None
    assert body["removed"] == []
    assert body["location_known"] is True


async def test_later_fetches_send_only_what_changed_and_what_to_drop(
    client: httpx.AsyncClient, db: AsyncSession, people: Cast
) -> None:
    kept = await _task(db)
    taken = await _task(db)
    first = await _fetch(client, people.arun)
    await client.post(f"/api/v1/requests/{taken.id}/claim", headers=people.kavya.headers)
    later = await _task(db)

    body = await _fetch(
        client,
        people.arun,
        since=first["server_time"],
        known=[str(kept.id), str(taken.id)],
    )

    assert body["removed"] == [str(taken.id)]
    assert str(later.id) in {t["id"] for t in body["tasks"]}


async def test_a_task_that_comes_into_range_is_sent_even_though_it_did_not_change(
    client: httpx.AsyncClient, db: AsyncSession, people: Cast
) -> None:
    there = await _task(db, location=TAMBARAM)
    first = await _fetch(client, people.arun)
    assert first["tasks"] == []
    await client.post(
        "/api/v1/volunteers/me/location",
        json={"lat": TAMBARAM[0], "lng": TAMBARAM[1]},
        headers=people.arun.headers,
    )

    body = await _fetch(
        client, people.arun, since=(datetime.now(UTC) + timedelta(seconds=30)).isoformat()
    )

    assert [t["id"] for t in body["tasks"]] == [str(there.id)]


# --- the volunteer's own state ---------------------------------------------------------


async def test_location_is_saved_at_most_every_fifteen_seconds(
    client: httpx.AsyncClient, db: AsyncSession, people: Cast
) -> None:
    async def report(lat: float) -> dict[str, Any]:
        response = await client.post(
            "/api/v1/volunteers/me/location",
            json={"lat": lat, "lng": 80.2},
            headers=people.arun.headers,
        )
        assert response.status_code == 200
        body: dict[str, Any] = response.json()
        return body

    assert (await report(13.0))["location_saved"] is True
    second = await report(13.1)

    assert second["location_saved"] is False
    assert second["lat"] == pytest.approx(13.0)


async def test_going_off_duty_takes_effect_at_once(
    client: httpx.AsyncClient, db: AsyncSession, people: Cast
) -> None:
    url = "/api/v1/volunteers/me/location"
    await client.post(url, json={"lat": 13.0, "lng": 80.2}, headers=people.arun.headers)

    response = await client.post(url, json={"is_available": False}, headers=people.arun.headers)

    assert response.json()["is_available"] is False
    profile = await db.get(VolunteerProfile, people.arun.user.id, populate_existing=True)
    assert profile is not None
    assert profile.is_available is False


async def test_half_a_position_is_refused(client: httpx.AsyncClient, people: Cast) -> None:
    response = await client.post(
        "/api/v1/volunteers/me/location", json={"lat": 13.0}, headers=people.arun.headers
    )
    assert response.status_code == 422


# --- photos ------------------------------------------------------------------------------


async def test_a_photo_is_stored_and_attached_to_the_update(
    client: httpx.AsyncClient, db: AsyncSession, people: Cast
) -> None:
    task = await _task(db, people.arun)
    photo_id = uuid.uuid4()
    for _ in range(2):  # sending it again is harmless
        uploaded = await client.put(
            f"/api/v1/uploads/{photo_id}", content=JPEG, headers=people.arun.headers
        )
        assert uploaded.status_code == 200
    url = uploaded.json()["url"]

    [result] = await _send(client, people.arun, _item(task, S.EN_ROUTE, photo_id=str(photo_id)))

    assert result["result"] == "applied"
    update = await db.scalar(select(TaskUpdate))
    assert update is not None
    assert update.photo_url == url
    event = await db.scalar(select(AuditEvent).where(AuditEvent.action == "field_note"))
    assert event is not None
    assert event.after == {"photo_url": url}
    for person, expected in ((people.arun, 200), (people.coordinator, 200), (people.kavya, 404)):
        assert (await client.get(url, headers=person.headers)).status_code == expected
    assert (await client.get(url)).status_code == 401


@pytest.mark.parametrize(
    ("content", "status"),
    [(b"<script>alert(1)</script>", 400), (b"\x89PNG\r\n", 400), (JPEG + b"0" * 400_000, 413)],
)
async def test_only_a_small_jpeg_is_accepted(
    client: httpx.AsyncClient, people: Cast, uploads: Path, content: bytes, status: int
) -> None:
    response = await client.put(
        f"/api/v1/uploads/{uuid.uuid4()}", content=content, headers=people.arun.headers
    )
    assert response.status_code == status
    assert _stored(uploads) == []


async def test_a_photo_that_never_arrived_does_not_hold_up_the_status(
    client: httpx.AsyncClient, db: AsyncSession, people: Cast
) -> None:
    task = await _task(db, people.arun)

    [result] = await _send(client, people.arun, _item(task, S.EN_ROUTE, photo_id=str(uuid.uuid4())))

    assert result["result"] == "applied"
    update = await db.scalar(select(TaskUpdate))
    assert update is not None
    assert update.photo_url is None
