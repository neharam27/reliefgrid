"""Camp managers keep occupancy and stock up to date, and everyone else hears about it."""

import asyncio
import json
import uuid

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.jwt import create_access_token
from app.config import Settings
from app.db.models import AuditEvent, CampInventory, ReliefCamp, User, UserRole
from app.realtime.pubsub import CHANNEL
from app.resources import Resources
from tests import factories
from tests.conftest import RoleHeaders


def _bearer(user: User, settings: Settings) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user.id, settings)}"}


@pytest.fixture
async def managed(db: AsyncSession, settings: Settings) -> tuple[ReliefCamp, dict[str, str]]:
    manager = await factories.make_user(db, UserRole.CAMP_MANAGER)
    camp = await factories.make_camp(db, capacity=100, occupancy=50, manager_id=manager.id)
    await db.commit()
    return camp, _bearer(manager, settings)


async def test_a_manager_adds_and_removes_people(
    client: httpx.AsyncClient, managed: tuple[ReliefCamp, dict[str, str]]
) -> None:
    camp, headers = managed
    url = f"/api/v1/camps/{camp.id}"

    added = await client.patch(url, json={"occupancy_delta": 5}, headers=headers)
    assert added.status_code == 200, added.text
    assert (added.json()["occupancy"], added.json()["free"]) == (55, 45)

    typed = await client.patch(url, json={"occupancy": 90}, headers=headers)
    assert typed.json()["occupancy"] == 90

    closed = await client.patch(url, json={"is_open": False}, headers=headers)
    assert closed.json()["is_open"] is False


async def test_occupancy_may_pass_capacity_by_twenty_percent_and_no_more(
    client: httpx.AsyncClient, managed: tuple[ReliefCamp, dict[str, str]]
) -> None:
    camp, headers = managed
    url = f"/api/v1/camps/{camp.id}"

    over = await client.patch(url, json={"occupancy": 110}, headers=headers)
    assert over.status_code == 200
    assert over.json()["over_capacity"] is True
    assert over.json()["free"] == 0

    limit = await client.patch(url, json={"occupancy": 120}, headers=headers)
    assert limit.json()["occupancy"] == 120

    refused = await client.patch(url, json={"occupancy_delta": 1}, headers=headers)
    assert refused.status_code == 422
    assert refused.json()["max_occupancy"] == 120
    assert (await client.get(url, headers=headers)).json()["occupancy"] == 120

    below = await client.patch(url, json={"occupancy": -1}, headers=headers)
    assert below.status_code == 422
    empty = await client.patch(url, json={"occupancy": 0}, headers=headers)
    assert empty.json()["occupancy"] == 0
    still = await client.patch(url, json={"occupancy_delta": -1}, headers=headers)
    assert still.status_code == 422

    # Lowering capacity cannot leave more people than the new limit allows.
    await client.patch(url, json={"occupancy": 60}, headers=headers)
    shrunk = await client.patch(url, json={"capacity": 40}, headers=headers)
    assert shrunk.status_code == 422


async def test_two_phones_adding_people_at_once_both_count(
    client: httpx.AsyncClient, managed: tuple[ReliefCamp, dict[str, str]]
) -> None:
    camp, headers = managed
    url = f"/api/v1/camps/{camp.id}"
    results = await asyncio.gather(
        *(client.patch(url, json={"occupancy_delta": 1}, headers=headers) for _ in range(20))
    )
    assert [r.status_code for r in results] == [200] * 20
    assert (await client.get(url, headers=headers)).json()["occupancy"] == 70


async def test_a_manager_cannot_touch_another_camp(
    client: httpx.AsyncClient,
    db: AsyncSession,
    managed: tuple[ReliefCamp, dict[str, str]],
) -> None:
    _, headers = managed
    other = await factories.make_camp(db, occupancy=10)
    await db.commit()

    patch = await client.patch(
        f"/api/v1/camps/{other.id}", json={"occupancy_delta": 1}, headers=headers
    )
    stock = await client.put(
        f"/api/v1/camps/{other.id}/inventory",
        json={"items": [{"item": "water_litres", "quantity": 1}]},
        headers=headers,
    )
    assert (patch.status_code, stock.status_code) == (403, 403)
    await db.refresh(other)
    assert other.occupancy == 10


async def test_coordinators_may_correct_any_camp_and_volunteers_may_not(
    client: httpx.AsyncClient,
    db: AsyncSession,
    as_role: RoleHeaders,
    managed: tuple[ReliefCamp, dict[str, str]],
) -> None:
    camp, _ = managed
    url = f"/api/v1/camps/{camp.id}"
    coordinator = await client.patch(
        url, json={"occupancy": 12}, headers=await as_role(UserRole.COORDINATOR)
    )
    volunteer = await client.patch(
        url, json={"occupancy": 13}, headers=await as_role(UserRole.VOLUNTEER)
    )
    assert (coordinator.status_code, volunteer.status_code) == (200, 403)


async def test_unknown_and_empty_changes_are_refused(
    client: httpx.AsyncClient, managed: tuple[ReliefCamp, dict[str, str]]
) -> None:
    camp, headers = managed
    url = f"/api/v1/camps/{camp.id}"
    for body in ({}, {"occupancy": 3, "occupancy_delta": 1}, {"manager_id": str(uuid.uuid4())}):
        assert (await client.patch(url, json=body, headers=headers)).status_code == 422
    assert (
        await client.patch(f"/api/v1/camps/{uuid.uuid4()}", json={"is_open": True}, headers=headers)
    ).status_code == 404


async def test_stock_is_added_updated_and_flagged_when_low(
    client: httpx.AsyncClient, managed: tuple[ReliefCamp, dict[str, str]]
) -> None:
    camp, headers = managed
    url = f"/api/v1/camps/{camp.id}/inventory"
    first = await client.put(
        url,
        json={
            "items": [
                {"item": "water_litres", "quantity": 500, "low_threshold": 200},
                {"item": "Blankets", "quantity": 30, "low_threshold": 40},
            ]
        },
        headers=headers,
    )
    assert first.status_code == 200, first.text
    stock = {row["item"]: row for row in first.json()["inventory"]}
    assert stock["blankets"]["is_low"] is True  # the key is made plain
    assert stock["water_litres"]["is_low"] is False
    assert first.json()["low_items"] == ["blankets"]

    # A new count replaces the old one; items not named stay as they were.
    second = await client.put(
        url,
        json={"items": [{"item": "water_litres", "quantity": 100, "low_threshold": 200}]},
        headers=headers,
    )
    stock = {row["item"]: row for row in second.json()["inventory"]}
    assert stock["water_litres"]["quantity"] == 100
    assert "blankets" in stock
    assert second.json()["low_items"] == ["blankets", "water_litres"]

    # Quantity equal to the threshold counts as low.
    edge = await client.put(
        url,
        json={"items": [{"item": "water_litres", "quantity": 200, "low_threshold": 200}]},
        headers=headers,
    )
    assert "water_litres" in edge.json()["low_items"]


async def test_items_can_be_named_in_tamil_and_with_punctuation(
    client: httpx.AsyncClient, managed: tuple[ReliefCamp, dict[str, str]]
) -> None:
    camp, headers = managed
    names = ["பாய்", "Rice (25 kg)", "First-aid kits", "Children's clothes", "2.5L water/ORS"]
    saved = await client.put(
        f"/api/v1/camps/{camp.id}/inventory",
        json={"items": [{"item": name, "quantity": 5} for name in names]},
        headers=headers,
    )
    assert saved.status_code == 200, saved.text
    assert {row["item"] for row in saved.json()["inventory"]} == {
        "பாய்",
        "rice_(25_kg)",
        "first-aid_kits",
        "children's_clothes",
        "2.5l_water/ors",
    }


async def test_an_item_can_be_taken_off_the_list(
    client: httpx.AsyncClient,
    db: AsyncSession,
    as_role: RoleHeaders,
    managed: tuple[ReliefCamp, dict[str, str]],
) -> None:
    camp, headers = managed
    url = f"/api/v1/camps/{camp.id}/inventory"
    await client.put(
        url,
        json={"items": [{"item": "பாய்", "quantity": 0}, {"item": "soap", "quantity": 9}]},
        headers=headers,
    )
    other = await factories.make_camp(db)
    await db.commit()
    elsewhere = await client.delete(
        f"/api/v1/camps/{other.id}/inventory", params={"item": "soap"}, headers=headers
    )
    volunteer = await client.delete(
        url, params={"item": "soap"}, headers=await as_role(UserRole.VOLUNTEER)
    )
    assert (elsewhere.status_code, volunteer.status_code) == (403, 403)

    removed = await client.delete(url, params={"item": "பாய்"}, headers=headers)
    assert removed.status_code == 200, removed.text
    assert [row["item"] for row in removed.json()["inventory"]] == ["soap"]
    assert removed.json()["low_items"] == []
    again = await client.delete(url, params={"item": "பாய்"}, headers=headers)
    assert again.status_code == 404
    actions = (
        await db.scalars(select(AuditEvent.action).where(AuditEvent.entity_id == camp.id))
    ).all()
    assert "inventory_removed" in actions


@pytest.mark.parametrize(
    "items",
    [
        [{"item": "<img src=x>", "quantity": 1}],
        [{"item": "   ", "quantity": 1}],
        [{"item": "x" * 41, "quantity": 1}],
        [{"item": "a\u0000b", "quantity": 1}],
        [{"item": "water litres!", "quantity": 1}],
        [{"item": "../etc", "quantity": 1}],
        [{"item": "water", "quantity": -1}],
        [{"item": "water", "quantity": 1}, {"item": "water", "quantity": 2}],
        [],
    ],
)
async def test_bad_stock_is_refused(
    client: httpx.AsyncClient, managed: tuple[ReliefCamp, dict[str, str]], items: list[object]
) -> None:
    camp, headers = managed
    response = await client.put(
        f"/api/v1/camps/{camp.id}/inventory", json={"items": items}, headers=headers
    )
    assert response.status_code == 422


async def test_every_change_is_audited_and_announced(
    client: httpx.AsyncClient,
    db: AsyncSession,
    managed: tuple[ReliefCamp, dict[str, str]],
    app_resources: Resources,
) -> None:
    camp, headers = managed
    pubsub = app_resources.redis.pubsub()
    await pubsub.subscribe(CHANNEL)
    await client.patch(f"/api/v1/camps/{camp.id}", json={"occupancy_delta": 7}, headers=headers)
    await client.put(
        f"/api/v1/camps/{camp.id}/inventory",
        json={"items": [{"item": "water_litres", "quantity": 1, "low_threshold": 5}]},
        headers=headers,
    )
    events = []
    for _ in range(20):
        message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=0.3)
        if message:
            events.append(json.loads(message["data"]))
        if len(events) == 2:
            break
    await pubsub.aclose()

    assert [e["type"] for e in events] == ["camp.updated", "camp.updated"]
    assert set(events[0]["audience"]) == {"coordinator", "volunteer"}
    assert events[0]["data"]["occupancy"] == 57
    assert events[1]["data"]["low_items"] == ["water_litres"]

    audited = (await db.scalars(select(AuditEvent).where(AuditEvent.entity_id == camp.id))).all()
    assert sorted(a.action for a in audited) == ["inventory_updated", "updated"]
    updated = next(a for a in audited if a.action == "updated")
    assert (updated.before, updated.after) == ({"occupancy": 50}, {"occupancy": 57})


async def test_a_change_that_changes_nothing_is_not_logged(
    client: httpx.AsyncClient, db: AsyncSession, managed: tuple[ReliefCamp, dict[str, str]]
) -> None:
    camp, headers = managed
    await client.patch(f"/api/v1/camps/{camp.id}", json={"occupancy": 50}, headers=headers)
    assert (await db.scalars(select(AuditEvent).where(AuditEvent.entity_id == camp.id))).all() == []


async def test_a_manager_finds_their_camp_and_a_new_manager_is_told_to_wait(
    client: httpx.AsyncClient,
    db: AsyncSession,
    settings: Settings,
    managed: tuple[ReliefCamp, dict[str, str]],
) -> None:
    camp, headers = managed
    db.add(CampInventory(camp_id=camp.id, item="food_packs", quantity=3, low_threshold=10))
    await db.commit()
    mine = (await client.get("/api/v1/camps/mine", headers=headers)).json()
    assert (mine["id"], mine["max_occupancy"]) == (str(camp.id), 120)
    assert mine["inventory"][0]["is_low"] is True

    newcomer = await factories.make_user(db, UserRole.CAMP_MANAGER)
    await db.commit()
    nobody = await client.get("/api/v1/camps/mine", headers=_bearer(newcomer, settings))
    assert nobody.status_code == 404


async def test_nearest_camp_skips_full_and_closed_ones(
    client: httpx.AsyncClient, db: AsyncSession, as_role: RoleHeaders
) -> None:
    lat, lng = factories.VELACHERY
    full = await factories.make_camp(db, name="Full", capacity=10, occupancy=10)
    closed = await factories.make_camp(db, name="Closed", is_open=False)
    far = await factories.make_camp(db, name="Far", location=(lat + 0.05, lng), occupancy=1)
    near = await factories.make_camp(db, name="Near", location=(lat + 0.01, lng), occupancy=99)
    await db.commit()
    assert {full.id, closed.id} and far.id and near.id

    found = await client.get(
        "/api/v1/camps/nearest",
        params={"lat": lat, "lng": lng, "limit": 5},
        headers=await as_role(UserRole.VOLUNTEER),
    )
    assert [(c["name"], c["free"]) for c in found.json()] == [("Near", 1), ("Far", 99)]
    assert found.json()[0]["distance_m"] == pytest.approx(1112, rel=0.02)
    bad = await client.get(
        "/api/v1/camps/nearest",
        params={"lat": 120, "lng": lng},
        headers=await as_role(UserRole.VOLUNTEER),
    )
    assert bad.status_code == 422
