"""The flood replay against a real database, queue and worker."""

import asyncio
import json
from collections.abc import AsyncIterator

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.jwt import create_access_token
from app.config import Settings
from app.db.models import (
    AuditEvent,
    HelpRequest,
    RawMessage,
    ReliefCamp,
    RequestCluster,
    RequestStatus,
    User,
    UserRole,
)
from app.demo.replay import control
from app.demo.replay.driver import KEY_PREFIX
from app.demo.replay.schemas import ReplayStart, ReplayStatus
from app.demo.replay.state import LOCK_KEY, ReplayStore
from app.intake import signing
from app.main import create_app
from app.realtime.pubsub import CHANNEL
from app.resources import Resources
from scripts.seed import seed
from tests import factories
from worker.main import Worker

URL = "/api/v1/demo/replay"
SEEDED_REQUESTS = 40


@pytest.fixture
async def seeded(db: AsyncSession, settings: Settings) -> None:
    await seed(db, settings)


@pytest.fixture
async def worker(app_resources: Resources, seeded: None) -> AsyncIterator[None]:
    stop = asyncio.Event()
    running = asyncio.create_task(Worker(app_resources).run(stop))
    yield
    stop.set()
    await running


async def _coordinator(db: AsyncSession, settings: Settings) -> dict[str, str]:
    user_id = await db.scalar(select(User.id).where(User.email == control.COORDINATOR_LOGIN))
    assert user_id is not None
    return {"Authorization": f"Bearer {create_access_token(user_id, settings)}"}


async def _play(app: FastAPI, resources: Resources, count: int, seed_: int) -> ReplayStatus:
    """A whole night in a few seconds, through the app's own routes."""
    night, status = control.plan(ReplayStart(count=count, seed=seed_))
    status.speed = 1500  # faster than the API allows, but slow enough for the worker to keep up
    assert status.run_id is not None
    assert await ReplayStore(resources.redis).acquire(status.run_id)
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://replay") as client:
        return await control.play(resources, client, night, status)


async def _replayed(db: AsyncSession) -> int:
    found = await db.scalar(
        select(func.count())
        .select_from(RawMessage)
        .where(RawMessage.idempotency_key.like(f"%:{KEY_PREFIX}%"))
    )
    return int(found or 0)


async def test_a_night_runs_through_the_real_routes(
    app: FastAPI, db: AsyncSession, app_resources: Resources, worker: None
) -> None:
    pubsub = app_resources.redis.pubsub()
    await pubsub.subscribe(CHANNEL)
    camps_before = dict((await db.execute(select(ReliefCamp.id, ReliefCamp.occupancy))).all())

    status = await _play(app, app_resources, count=80, seed_=5)

    assert status.state == "finished"
    assert (status.sent, status.failed) == (80, 0)
    assert status.sim_seconds == status.duration_seconds
    assert status.claimed > 0 and status.resolved > 0 and status.approved > 0
    assert await _replayed(db) == 80
    # More than the form's limit of 10 a minute, all from one address, all accepted.
    forms = await db.scalar(
        select(func.count())
        .select_from(RawMessage)
        .where(RawMessage.idempotency_key.like(f"web_form:{KEY_PREFIX}%"))
    )
    assert forms is not None and forms > 30
    camps_after = dict((await db.execute(select(ReliefCamp.id, ReliefCamp.occupancy))).all())
    assert camps_after != camps_before
    claims = await db.scalar(
        select(func.count()).select_from(AuditEvent).where(AuditEvent.action == "claimed")
    )
    assert claims == status.claimed
    assert await app_resources.redis.exists(LOCK_KEY) == 0

    states: list[str] = []
    async with asyncio.timeout(20):
        while "finished" not in states:
            message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=0.3)
            if not message:
                continue
            event = json.loads(message["data"])
            if event["type"] == "replay.progress":
                assert "curve" not in event["data"]
                states.append(event["data"]["state"])
    await pubsub.aclose()
    assert "running" in states and states[-1] == "finished"


async def test_the_next_night_clears_only_what_the_last_one_made(
    app: FastAPI, db: AsyncSession, app_resources: Resources, worker: None
) -> None:
    await _play(app, app_resources, count=40, seed_=1)
    await _play(app, app_resources, count=20, seed_=1)

    assert await _replayed(db) == 20
    seeded_left = await db.scalar(
        select(func.count())
        .select_from(HelpRequest)
        .join(RawMessage, RawMessage.id == HelpRequest.raw_message_id)
        .where(
            func.coalesce(RawMessage.idempotency_key, "").not_like(f"%:{KEY_PREFIX}%"),
        )
    )
    assert seeded_left == SEEDED_REQUESTS


async def test_a_real_report_that_joined_a_replayed_one_survives(
    db: AsyncSession, clean_state: None
) -> None:
    replayed = await factories.make_request(db)
    message = await db.get_one(RawMessage, replayed.raw_message_id)
    message.idempotency_key = f"sms:{KEY_PREFIX}abc-1"
    real = await factories.make_request(db, status=RequestStatus.NEEDS_REVIEW, is_primary=False)
    cluster = RequestCluster(primary_request_id=replayed.id, member_count=2)
    db.add(cluster)
    await db.flush()
    replayed.cluster_id = real.cluster_id = cluster.id
    real_id, cluster_id = real.id, cluster.id
    await db.commit()

    assert await control.clear_previous(db) == 1

    db.expire_all()
    kept = await db.get_one(HelpRequest, real_id)
    group = await db.get_one(RequestCluster, cluster_id)
    assert (kept.is_primary, group.primary_request_id, group.member_count) == (True, real_id, 1)


async def test_clearing_waits_for_a_worker_that_is_still_writing(
    db: AsyncSession, app_resources: Resources
) -> None:
    """The last night's messages may still be coming off the queue when the next one starts."""
    pending = await factories.make_request(db)
    message_id = pending.raw_message_id
    message = await db.get_one(RawMessage, message_id)
    message.idempotency_key = f"sms:{KEY_PREFIX}abc-1"
    await db.delete(pending)  # the message is stored; its request is not written yet
    await db.commit()

    async with app_resources.sessions() as worker_session:
        await factories.make_request(worker_session, raw_message_id=message_id)
        clearing = asyncio.create_task(control.clear_previous(db))
        await asyncio.sleep(0.3)
        assert not clearing.done()  # waiting, rather than deleting around the worker
        await worker_session.commit()

    async with asyncio.timeout(10):
        assert await clearing == 1
    assert (
        await db.scalar(
            select(func.count()).select_from(RawMessage).where(RawMessage.id == message_id)
        )
        == 0
    )


async def test_start_stop_and_follow_over_the_api(
    client: httpx.AsyncClient,
    app: FastAPI,
    db: AsyncSession,
    settings: Settings,
    worker: None,
) -> None:
    headers = await _coordinator(db, settings)
    assert (await client.get(f"{URL}/status", headers=headers)).json()["state"] == "idle"

    started = await client.post(f"{URL}/start", json={"count": 30, "seed": 3}, headers=headers)

    assert started.status_code == 202, started.text
    body = started.json()
    assert (body["state"], body["seed"], sum(body["curve"])) == ("running", 3, 30)
    again = await client.post(f"{URL}/start", json={}, headers=headers)
    assert again.status_code == 409

    assert (await client.post(f"{URL}/stop", headers=headers)).status_code == 200
    async with asyncio.timeout(20):
        await asyncio.gather(*app.state.replays)
    after = (await client.get(f"{URL}/status", headers=headers)).json()
    assert after["state"] == "stopped"
    assert after["curve"] == body["curve"]


async def test_a_replay_whose_process_died_reads_as_stopped(
    app_resources: Resources, clean_state: None
) -> None:
    store = ReplayStore(app_resources.redis)
    await store.save(ReplayStatus(state="running", run_id="gone"))

    assert (await store.load()).state == "stopped"


@pytest.mark.parametrize(
    "options", [{"speed": 0}, {"speed": 10_000}, {"count": 0}, {"count": 100_000}, {"seed": -1}]
)
async def test_impossible_options_are_refused(
    client: httpx.AsyncClient, db: AsyncSession, settings: Settings, options: dict[str, int]
) -> None:
    coordinator = await factories.make_user(db, UserRole.COORDINATOR)
    await db.commit()
    headers = {"Authorization": f"Bearer {create_access_token(coordinator.id, settings)}"}

    response = await client.post(f"{URL}/start", json=options, headers=headers)

    assert response.status_code == 422


async def test_without_the_demo_data_it_says_so(
    client: httpx.AsyncClient, db: AsyncSession, settings: Settings
) -> None:
    admin = await factories.make_user(db, UserRole.ADMIN)
    await db.commit()
    headers = {"Authorization": f"Bearer {create_access_token(admin.id, settings)}"}

    response = await client.post(f"{URL}/start", headers=headers)

    assert response.status_code == 409
    assert "demo data" in response.json()["detail"]


def test_it_is_not_mounted_outside_demo_mode(settings: Settings) -> None:
    real = create_app(settings.model_copy(update={"demo_mode": False}))
    assert not any("/demo/replay" in path for path in real.openapi()["paths"])


FORM = {"phone": "+919000000042", "description": "Water rising in Velachery, need food"}


async def _send_signed(client: httpx.AsyncClient, secret: str) -> int:
    raw = json.dumps(FORM).encode()
    headers = {
        "Content-Type": "application/json",
        signing.SIGNATURE_HEADER: signing.sign(raw, secret),
    }
    return (await client.post("/api/v1/intake/form", content=raw, headers=headers)).status_code


async def test_only_the_right_signature_lifts_the_form_limit(
    client: httpx.AsyncClient, settings: Settings
) -> None:
    secret = settings.webhook_secret.get_secret_value()
    limit = settings.rate_limit_form_per_minute

    signed = [await _send_signed(client, secret) for _ in range(limit + 3)]
    wrong = [await _send_signed(client, "not-the-secret") for _ in range(limit + 1)]

    assert set(signed) == {202}
    assert wrong[-1] == 429
