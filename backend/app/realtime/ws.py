"""WS /api/v1/ws: live events, filtered for each connection.

One Redis subscriber per API process copies events to every connection's own queue, so a
slow browser never holds up the others. Losing an event only delays a screen: a client
refetches when it reconnects, and the server disconnects anyone it may have missed.
"""

import asyncio
import json
import math
import time
import uuid
from collections.abc import Coroutine
from contextlib import suppress
from datetime import UTC, datetime
from typing import Any

import structlog
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from geoalchemy2 import Geometry
from redis.asyncio.client import PubSub
from sqlalchemy import cast, func, select
from starlette.websockets import WebSocketDisconnected

from app.auth.jwt import decode_access_claims
from app.auth.service import is_usable
from app.db.models import User, UserRole, VolunteerProfile
from app.errors import UnauthorizedError
from app.metrics import WS_CONNECTIONS
from app.realtime.pubsub import CHANNEL, Event
from app.requests.schemas import RequestOut
from app.requests.service import COORDINATOR_ROLES
from app.requests.state_machine import HELD
from app.requests.visibility import redact
from app.resources import Resources
from app.stats.service import counters

UNAUTHORIZED = 4401
TRY_AGAIN = 1013
GOING_AWAY = 1001
VOLUNTEER_RADIUS_M = 10_000
HEARTBEAT_SECONDS = 20.0
STATS_SECONDS = 5.0
OUTBOX_SIZE = 500

log = structlog.get_logger(__name__)
router = APIRouter(tags=["realtime"])


def distance_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Great-circle distance between two (lat, lng) points."""
    lat1, lng1, lat2, lng2 = map(math.radians, (*a, *b))
    h = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    )
    return 12_742_000 * math.asin(math.sqrt(h))


class Subscriber:
    """One connection: who it is, and what is waiting to be sent to it."""

    def __init__(
        self, user_id: uuid.UUID, role: UserRole, location: tuple[float, float] | None
    ) -> None:
        self.user_id = user_id
        self.role = role
        self.location = location
        self.outbox: asyncio.Queue[str] = asyncio.Queue(OUTBOX_SIZE)
        self.close_code: int | None = None
        self.closing = asyncio.Event()

    def offer(self, message: dict[str, Any]) -> None:
        try:
            self.outbox.put_nowait(json.dumps(message))
        except asyncio.QueueFull:
            self.close(TRY_AGAIN)  # it has fallen behind; it will reconnect and refetch

    def close(self, code: int) -> None:
        self.close_code = self.close_code or code
        self.closing.set()


def view_for(event: Event, to: Subscriber) -> dict[str, Any] | None:
    """What this person receives of an event, or None if it is not for them."""
    message = event.model_dump(mode="json", exclude={"notify"})
    if to.role in COORDINATOR_ROLES:
        return message if {"coordinator", "admin"} & set(event.audience) else None
    if to.role is not UserRole.VOLUNTEER or "volunteer" not in event.audience:
        return None
    if not event.type.startswith("request."):
        return message

    request = RequestOut.model_validate(event.data)
    mine = request.claimed_by == to.user_id and request.status in HELD
    near = (
        to.location is not None
        and request.lat is not None
        and request.lng is not None
        and distance_m(to.location, (request.lat, request.lng)) <= VOLUNTEER_RADIUS_M
    )
    # Someone who was holding it must hear that they no longer do, wherever they are.
    if not (mine or near or to.user_id in event.notify):
        return None
    if not mine:
        message["data"] = redact(request).model_dump(mode="json")
    return message


class Hub:
    def __init__(self, resources: Resources) -> None:
        self.resources = resources
        self.subscribers: set[Subscriber] = set()
        self._tasks: list[asyncio.Task[None]] = []
        self._starting = asyncio.Lock()
        self._stopping = asyncio.Event()

    async def add(self, subscriber: Subscriber) -> None:
        """Returns once events published from now on will reach the subscriber."""
        async with self._starting:
            if not self._tasks or any(task.done() for task in self._tasks):
                await self._cancel()
                pubsub = self.resources.redis.pubsub()
                await pubsub.subscribe(CHANNEL)
                await pubsub.get_message(timeout=5.0)  # the server's confirmation
                self._stopping = asyncio.Event()
                self._tasks = [
                    asyncio.create_task(self._listen(pubsub, self._stopping)),
                    asyncio.create_task(self._tick()),
                ]
            self.subscribers.add(subscriber)
        WS_CONNECTIONS.set(len(self.subscribers))

    def remove(self, subscriber: Subscriber) -> None:
        self.subscribers.discard(subscriber)
        WS_CONNECTIONS.set(len(self.subscribers))

    async def stop(self) -> None:
        for subscriber in self.subscribers:
            subscriber.close(GOING_AWAY)
        await self._cancel()

    async def _cancel(self) -> None:
        # A Redis read can swallow a cancellation, so the listener also checks this flag.
        self._stopping.set()
        for task in self._tasks:
            task.cancel()
        for task in self._tasks:
            with suppress(asyncio.CancelledError, Exception):
                await task
        self._tasks = []

    async def _listen(self, pubsub: PubSub, stopping: asyncio.Event) -> None:
        try:
            while not stopping.is_set():
                message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
                if message is not None:
                    self._deliver(message["data"])
        except Exception:
            log.warning("ws.subscriber_lost", exc_info=True)
            for subscriber in self.subscribers:
                subscriber.close(TRY_AGAIN)  # events were missed, so make them refetch
        finally:
            with suppress(Exception):
                await pubsub.aclose()

    def _deliver(self, raw: bytes) -> None:
        try:
            event = Event.model_validate_json(raw)
            for subscriber in list(self.subscribers):
                if (message := view_for(event, subscriber)) is not None:
                    subscriber.offer(message)
        except ValueError:
            log.warning("ws.bad_event", exc_info=True)

    async def _tick(self) -> None:
        """Counters for the dashboard. Computed here, so they cost one query per process."""
        while True:
            await asyncio.sleep(STATS_SECONDS)
            watching = [s for s in self.subscribers if s.role in COORDINATOR_ROLES]
            if not watching:
                continue
            try:
                async with self.resources.sessions() as session:
                    data = (await counters(session)).model_dump(mode="json")
            except Exception:
                log.warning("ws.stats_failed", exc_info=True)
                continue
            event = Event(type="stats.tick", trace_id=None, audience=["coordinator"], data=data)
            for subscriber in watching:
                subscriber.offer(event.model_dump(mode="json", exclude={"notify"}))


async def _identify(resources: Resources, user_id: uuid.UUID) -> Subscriber | None:
    """Reads the role and location afresh, so changes apply to open connections."""
    async with resources.sessions() as session:
        user = await session.get(User, user_id)
        if user is None or not is_usable(user, resources.settings):
            return None
        location = None
        if user.role is UserRole.VOLUNTEER:
            point = cast(VolunteerProfile.last_location, Geometry)
            found = (
                await session.execute(
                    select(func.ST_Y(point), func.ST_X(point)).where(
                        VolunteerProfile.user_id == user_id,
                        VolunteerProfile.last_location.is_not(None),
                    )
                )
            ).first()
            location = None if found is None else (found[0], found[1])
        return Subscriber(user_id, user.role, location)


async def _send(websocket: WebSocket, subscriber: Subscriber) -> None:
    while True:
        await websocket.send_text(await subscriber.outbox.get())


async def _receive(websocket: WebSocket) -> None:
    while True:  # clients have nothing to say; reading is how we notice they left
        await websocket.receive_text()


async def _heartbeat(resources: Resources, subscriber: Subscriber) -> None:
    while True:
        await asyncio.sleep(HEARTBEAT_SECONDS)
        current = await _identify(resources, subscriber.user_id)
        if current is None or current.role is not subscriber.role:
            subscriber.close(UNAUTHORIZED)
            return
        subscriber.location = current.location
        subscriber.offer({"type": "ping", "ts": datetime.now(UTC).isoformat()})


@router.websocket("/ws")
async def events_socket(websocket: WebSocket, token: str = "") -> None:
    resources: Resources = websocket.app.state.resources
    hub: Hub = websocket.app.state.hub
    await websocket.accept()  # a browser only sees our close code on an accepted socket
    try:
        user_id, expires_at = decode_access_claims(token, resources.settings)
        subscriber = await _identify(resources, user_id)
    except UnauthorizedError:
        subscriber = None
    if subscriber is None:
        await websocket.close(UNAUTHORIZED)
        return

    await hub.add(subscriber)
    subscriber.offer(
        {"type": "hello", "user_id": str(subscriber.user_id), "role": subscriber.role.value}
    )
    jobs: list[Coroutine[Any, Any, Any]] = [
        _send(websocket, subscriber),
        _receive(websocket),
        _heartbeat(resources, subscriber),
        subscriber.closing.wait(),
    ]
    tasks = [asyncio.create_task(job) for job in jobs]
    try:
        # The connection lasts no longer than the token that opened it.
        done, _ = await asyncio.wait(
            tasks, timeout=max(0.0, expires_at - time.time()), return_when=asyncio.FIRST_COMPLETED
        )
        if not done:
            subscriber.close(UNAUTHORIZED)
    finally:
        hub.remove(subscriber)
        for task in tasks:
            task.cancel()
        results = await asyncio.gather(*tasks, return_exceptions=True)
        for result in results:
            gone = isinstance(
                result, WebSocketDisconnect | WebSocketDisconnected
            )  # a client leaving
            if isinstance(result, Exception) and not gone:
                log.warning("ws.connection_failed", exc_info=result)
        with suppress(Exception):  # the other side may be gone already
            await websocket.close(subscriber.close_code or 1000)
