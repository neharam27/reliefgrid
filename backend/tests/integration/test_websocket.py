"""The live feed, over a real socket to a real server."""

import asyncio
import json
import logging
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import jwt
import pytest
import uvicorn
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed

from app.auth.jwt import create_access_token
from app.config import Settings
from app.db.models import AuditEvent, RawMessage, RequestStatus, User, UserRole
from app.logging import TRACE_HEADER
from app.realtime import ws
from app.realtime.pubsub import Event, publish, request_event
from app.resources import Resources
from tests import factories
from worker.main import Worker
from worker.pipeline import process_message

S = RequestStatus
LAT, LNG = factories.VELACHERY
FAR = (LAT + 0.2, LNG)  # about 22 km north


@pytest.fixture
async def server(app: FastAPI, clean_state: None) -> AsyncIterator[str]:
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=0,
        log_config=None,
        lifespan="off",
        timeout_graceful_shutdown=5,  # a stuck connection must fail the run, not freeze it
    )
    running = uvicorn.Server(config)
    task = asyncio.create_task(running.serve())
    while not running.started:  # noqa: ASYNC110 - uvicorn offers no event to wait on
        await asyncio.sleep(0.01)
    port = running.servers[0].sockets[0].getsockname()[1]
    yield f"ws://127.0.0.1:{port}/api/v1/ws"
    await asyncio.wait_for(app.state.hub.stop(), 10)
    running.should_exit = True
    await asyncio.wait_for(task, 10)


@pytest.fixture
def resources(app: FastAPI) -> Resources:
    return app.state.resources  # type: ignore[no-any-return]


class Listener:
    def __init__(self, socket: ClientConnection) -> None:
        self.socket = socket

    async def next(self) -> dict[str, Any]:
        return json.loads(await asyncio.wait_for(self.socket.recv(), 5))  # type: ignore[no-any-return]

    async def until(self, event_type: str) -> list[dict[str, Any]]:
        """Everything received up to and including the first message of this type."""
        seen = [await self.next()]
        while seen[-1]["type"] != event_type:
            seen.append(await self.next())
        return seen

    async def close_code(self) -> int | None:
        with pytest.raises(ConnectionClosed):
            while True:
                await self.next()
        return self.socket.close_code


@pytest.fixture
async def listen(server: str, settings: Settings) -> AsyncIterator[Any]:
    sockets: list[ClientConnection] = []

    async def open_as(user: User) -> Listener:
        socket = await connect(f"{server}?token={create_access_token(user.id, settings)}")
        sockets.append(socket)
        listener = Listener(socket)
        hello = await listener.next()
        assert (hello["type"], hello["user_id"], hello["role"]) == (
            "hello",
            str(user.id),
            user.role.value,
        )
        return listener

    yield open_as
    for socket in sockets:
        await socket.close()


async def _marker(resources: Resources) -> None:
    """Published last, so a listener that has it has had everything before it."""
    await publish(
        resources.redis,
        Event(type="test.marker", trace_id=None, audience=["coordinator", "volunteer"], data={}),
    )


async def test_coordinator_hears_of_a_report_once_it_is_processed(
    client: httpx.AsyncClient, db: AsyncSession, resources: Resources, listen: Any
) -> None:
    coordinator = await factories.make_user(db, UserRole.COORDINATOR)
    await db.commit()
    listener = await listen(coordinator)

    report = {"description": "Water rising, need a boat", "lat": LAT, "lng": LNG}
    accepted = await client.post("/api/v1/intake/form", json=report | {"phone": "+919000000007"})
    message = await db.scalar(
        select(RawMessage).where(RawMessage.tracking_code == accepted.json()["tracking_code"])
    )
    assert message is not None
    await process_message(resources, message.id)

    event = (await listener.until("request.created"))[-1]
    assert event["data"]["contact_phone"] == "+919000000007"
    assert event["data"]["status"] == "needs_review"
    assert event["trace_id"] == message.trace_id
    assert "notify" not in event


@pytest.mark.parametrize("token", ["", "not-a-token", "expired", "refresh-type"])
async def test_bad_token_is_closed_with_4401(server: str, settings: Settings, token: str) -> None:
    claims = {"sub": str(uuid.uuid4()), "type": "access", "exp": datetime.now(UTC)}
    if token == "expired":
        claims["exp"] = datetime.now(UTC) - timedelta(minutes=1)
    if token == "refresh-type":
        claims |= {"type": "refresh", "exp": datetime.now(UTC) + timedelta(minutes=5)}
    if token in ("expired", "refresh-type"):
        key = settings.jwt_secret.get_secret_value()
        token = jwt.encode(claims, key, algorithm="HS256")
    async with connect(f"{server}?token={token}") as socket:
        assert await Listener(socket).close_code() == 4401


async def test_deactivated_user_is_refused(
    server: str, db: AsyncSession, settings: Settings
) -> None:
    user = await factories.make_user(db, UserRole.COORDINATOR, is_active=False)
    await db.commit()
    async with connect(f"{server}?token={create_access_token(user.id, settings)}") as socket:
        assert await Listener(socket).close_code() == 4401


async def test_connection_ends_when_its_token_does(
    server: str, db: AsyncSession, settings: Settings
) -> None:
    user = await factories.make_user(db, UserRole.COORDINATOR)
    await db.commit()
    claims = {
        "sub": str(user.id),
        "type": "access",
        "exp": datetime.now(UTC) + timedelta(seconds=2),
    }
    token = jwt.encode(claims, settings.jwt_secret.get_secret_value(), algorithm="HS256")
    async with connect(f"{server}?token={token}") as socket:
        listener = Listener(socket)
        assert (await listener.next())["type"] == "hello"
        assert await listener.close_code() == 4401


async def test_heartbeat_pings_and_drops_someone_deactivated_since(
    db: AsyncSession, listen: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ws, "HEARTBEAT_SECONDS", 0.2)
    user = await factories.make_user(db, UserRole.COORDINATOR)
    await db.commit()
    listener = await listen(user)
    assert (await listener.until("ping"))[-1]["ts"]
    user.is_active = False
    await db.commit()
    assert await listener.close_code() == 4401


async def test_volunteer_hears_of_nearby_and_own_requests_only(
    db: AsyncSession, resources: Resources, listen: Any
) -> None:
    volunteer = await factories.make_volunteer(db)
    phone: dict[str, Any] = {
        "contact_phone": "+919000000055",
        "description": "Call 90000 00055, water rising",
    }
    near = await factories.make_request(db, **phone)
    far = await factories.make_request(db, location=FAR, **phone)
    unreviewed = await factories.make_request(db, status=S.NEEDS_REVIEW)
    held = await factories.make_request(
        db, status=S.EN_ROUTE, claimed_by=volunteer.id, location=FAR, **phone
    )
    await db.commit()
    listener = await listen(volunteer)

    for request in (far, unreviewed, near, held):
        await publish(resources.redis, request_event("request.updated", request))
    await _marker(resources)

    received = (await listener.until("test.marker"))[:-1]
    by_id = {event["data"]["id"]: event["data"] for event in received}
    assert set(by_id) == {str(near.id), str(held.id)}
    assert by_id[str(near.id)]["contact_phone"] is None
    assert "00055" not in by_id[str(near.id)]["description"]
    assert by_id[str(held.id)]["contact_phone"] == "+919000000055"


async def test_volunteer_taken_off_a_distant_task_is_told(
    client: httpx.AsyncClient, db: AsyncSession, listen: Any, settings: Settings
) -> None:
    first = await factories.make_volunteer(db)
    second = await factories.make_volunteer(db)
    coordinator = await factories.make_user(db, UserRole.COORDINATOR)
    request = await factories.make_request(
        db, status=S.CLAIMED, claimed_by=first.id, location=FAR, contact_phone="+919000000066"
    )
    await db.commit()
    listener = await listen(first)

    response = await client.post(
        f"/api/v1/requests/{request.id}/assign",
        json={"volunteer_id": str(second.id)},
        headers={"Authorization": f"Bearer {create_access_token(coordinator.id, settings)}"},
    )
    assert response.status_code == 200

    updates = [await listener.next()]
    while updates[-1]["data"]["claimed_by"] != str(second.id):
        updates.append(await listener.next())
    assert updates[-1]["data"]["contact_phone"] is None


async def test_camp_manager_hears_no_requests(
    db: AsyncSession, resources: Resources, listen: Any
) -> None:
    manager = await factories.make_user(db, UserRole.CAMP_MANAGER)
    request = await factories.make_request(db)
    await db.commit()
    listener = await listen(manager)
    await publish(resources.redis, request_event("request.updated", request))
    await publish(
        resources.redis,
        Event(type="test.marker", trace_id=None, audience=["volunteer"], data={}),
    )
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(listener.socket.recv(), 0.5)


async def test_coordinator_gets_counters_periodically(
    db: AsyncSession, listen: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ws, "STATS_SECONDS", 0.2)
    coordinator = await factories.make_user(db, UserRole.COORDINATOR)
    await factories.make_request(db)
    await db.commit()
    listener = await listen(coordinator)
    assert (await listener.until("stats.tick"))[-1]["data"]["open"] == 1


async def test_one_trace_id_follows_a_message_all_the_way(
    client: httpx.AsyncClient, db: AsyncSession, resources: Resources, listen: Any
) -> None:
    """Intake, the queue's attribute, the worker's logs, the audit log and the live event."""
    coordinator = await factories.make_user(db, UserRole.COORDINATOR)
    await db.commit()
    listener = await listen(coordinator)
    configured = logging.getLogger().handlers[0].formatter
    assert configured is not None
    formatter: logging.Formatter = configured
    lines: list[dict[str, Any]] = []

    class Collect(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            lines.append(json.loads(formatter.format(record)))

    handler = Collect()
    logging.getLogger().addHandler(handler)
    try:
        report = {"phone": "+919000000008", "description": "Need food", "lat": LAT, "lng": LNG}
        accepted = await client.post("/api/v1/intake/form", json=report)
        trace_id = accepted.headers[TRACE_HEADER]

        (queued,) = await resources.queue.receive(10, 5)
        assert queued.trace_id == trace_id
        await Worker(resources).handle(queued)
    finally:
        logging.getLogger().removeHandler(handler)

    message = await db.scalar(select(RawMessage))
    assert message is not None and message.trace_id == trace_id
    logged = {line["event"]: line.get("trace_id") for line in lines}
    assert logged["request.completed"] == trace_id  # the API's line
    assert logged["worker.request_created"] == trace_id  # the worker's
    audited = await db.scalar(select(AuditEvent.trace_id).where(AuditEvent.action == "created"))
    assert audited == trace_id
    event = (await listener.until("request.created"))[-1]
    assert event["trace_id"] == trace_id


async def test_the_token_never_reaches_the_logs(
    db: AsyncSession,
    listen: Any,
) -> None:
    configured = logging.getLogger().handlers[0].formatter
    assert configured is not None
    formatter: logging.Formatter = configured
    lines: list[str] = []

    class Collect(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            lines.append(formatter.format(record))

    handler = Collect()
    logging.getLogger().addHandler(handler)
    try:
        coordinator = await factories.make_user(db, UserRole.COORDINATOR)
        await db.commit()
        await listen(coordinator)
    finally:
        logging.getLogger().removeHandler(handler)
    socket_lines = [line for line in lines if "/api/v1/ws" in line]
    assert socket_lines, "expected the server to log the connection"
    assert all("token=[redacted]" in line and "eyJ" not in line for line in socket_lines)


def test_a_connection_that_falls_behind_is_dropped() -> None:
    slow = ws.Subscriber(uuid.uuid4(), UserRole.COORDINATOR, None)
    for _ in range(ws.OUTBOX_SIZE + 1):
        slow.offer({"type": "x"})
    assert slow.closing.is_set()
    assert slow.close_code == ws.TRY_AGAIN


def test_distance_matches_a_known_pair() -> None:
    assert ws.distance_m((LAT, LNG), FAR) == pytest.approx(22_240, rel=0.01)
