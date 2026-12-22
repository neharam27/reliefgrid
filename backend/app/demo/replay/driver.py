"""Acts out a scenario over HTTP, as the people in it would.

Messages go to the form and webhook endpoints, volunteers claim and report through their own
routes, a coordinator releases urgent requests and camp numbers go up. Nothing writes to the
database directly, so a replay exercises the same code as a real night.

Durations are in simulated seconds; `speed` of them pass in each real second.
"""

import asyncio
import contextlib
import json
import math
import random
import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx
import structlog

from app.demo.replay.scenario import NIGHT_SECONDS, Message, Scenario, rain_mm_per_hour
from app.intake import signing

log = structlog.get_logger(__name__)

API = "/api/v1"
# Marks what a replay created, so that the next one can clear it away.
KEY_PREFIX = "flood-replay-"

_MINUTE = 60
_POSTS_AT_ONCE = 20
# The coordinator releases requests that are waiting only because they are urgent. Possible
# duplicates and spam stay in the queue for the person watching.
_ROUTINE_REVIEW = {"critical", "low_geocode_confidence"}
_REVIEW_DELAY = 8 * _MINUTE
_APPROVALS_PER_MINUTE = 0.5
_SEARCH_RADIUS_M = 4000
_LOCATION_EVERY_REAL_SECONDS = 15.5  # the server saves at most one in 15 s
# Wading, driving on flooded roads and rowing are all slow.
_KMH = {"vehicle": 5.0, "boat": 3.5}
_WALKING_KMH = 2.0
_CAMP_UPDATE_EVERY = 10 * _MINUTE
_CAMP_FILL_PER_MM = 0.004  # share of capacity arriving for each mm of rain


@dataclass
class Tally:
    sent: int = 0
    failed: int = 0
    approved: int = 0
    claimed: int = 0
    resolved: int = 0


def _km(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.hypot((a[0] - b[0]) * 111.2, (a[1] - b[1]) * 108.4)


class Replay:
    def __init__(
        self,
        client: httpx.AsyncClient,
        scenario: Scenario,
        *,
        speed: float,
        run_id: str,
        webhook_secret: str,
        token_for: Callable[[uuid.UUID], str],
        coordinator_id: uuid.UUID,
        volunteer_ids: Sequence[uuid.UUID],
    ) -> None:
        self.client = client
        self.scenario = scenario
        self.speed = speed
        self.run_id = run_id
        self.tally = Tally()
        self.stopped = False
        self._secret = webhook_secret
        self._token_for = token_for
        self._coordinator = coordinator_id
        self._volunteers = volunteer_ids
        self._done = asyncio.Event()
        self._began: float | None = None
        self._since = datetime.now(UTC)

    @property
    def sim_seconds(self) -> float:
        if self._began is None:
            return 0.0
        return min(NIGHT_SECONDS, (time.monotonic() - self._began) * self.speed)

    def stop(self) -> None:
        self.stopped = True
        self._done.set()

    async def run(self) -> None:
        self._began = time.monotonic()
        self._since = datetime.now(UTC)
        async with asyncio.TaskGroup() as crowd:
            crowd.create_task(self._coordinate())
            crowd.create_task(self._fill_camps())
            for number, volunteer in enumerate(self._volunteers):
                crowd.create_task(self._volunteer(number, volunteer))
            await self._send_all()
            await self._pause(NIGHT_SECONDS - self.sim_seconds)
            self._done.set()

    async def _pause(self, sim_seconds: float) -> bool:
        """Waits that much simulated time. False once the replay is over."""
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(self._done.wait(), max(0.0, sim_seconds) / self.speed)
        return not self._done.is_set()

    # --- requests -----------------------------------------------------------------------

    async def _request(
        self, method: str, path: str, *, user: uuid.UUID | None = None, **kwargs: Any
    ) -> Any:
        """The response body, or None if the API said no. Never raises for a refusal."""
        headers = kwargs.pop("headers", {})
        if user is not None:
            headers["Authorization"] = f"Bearer {self._token_for(user)}"
        try:
            response = await self.client.request(method, API + path, headers=headers, **kwargs)
        except httpx.HTTPError as error:
            log.warning("replay.request_failed", path=path, error=type(error).__name__)
            return None
        if response.is_success:
            return response.json()
        # Somebody else getting there first is part of the night, not a fault.
        if response.status_code != 409:
            log.warning("replay.refused", path=path, status=response.status_code)
        return None

    # --- messages -----------------------------------------------------------------------

    async def _send_all(self) -> None:
        slots = asyncio.Semaphore(_POSTS_AT_ONCE)
        async with asyncio.TaskGroup() as posts:
            for message in self.scenario.messages:
                if not await self._pause(message.at - self.sim_seconds):
                    return
                await slots.acquire()
                posts.create_task(self._send(message)).add_done_callback(lambda _: slots.release())

    async def _send(self, message: Message) -> None:
        key = f"{KEY_PREFIX}{self.run_id}-{message.number}"
        payload: dict[str, Any]
        if message.channel == "form":
            path = "/intake/form"
            payload = {
                "phone": message.phone,
                "description": message.text,
                "lat": message.lat,
                "lng": message.lng,
            }
        else:
            path = f"/intake/webhook/{message.channel}"
            payload = {"from": message.phone, "body": message.text, "message_id": key}
        raw = json.dumps(payload, ensure_ascii=False).encode()
        headers = {
            "Content-Type": "application/json",
            "Idempotency-Key": key,
            signing.SIGNATURE_HEADER: signing.sign(raw, self._secret),
        }
        if await self._request("POST", path, content=raw, headers=headers) is None:
            self.tally.failed += 1
        else:
            self.tally.sent += 1

    # --- the coordinator ----------------------------------------------------------------

    async def _coordinate(self) -> None:
        first_seen: dict[str, float] = {}
        allowance, last = 0.0, 0.0
        while await self._pause(2 * _MINUTE):
            now = self.sim_seconds
            allowance = min(10.0, allowance + (now - last) / _MINUTE * _APPROVALS_PER_MINUTE)
            last = now
            queue = await self._request(
                "GET", "/review-queue", user=self._coordinator, params={"limit": 200}
            )
            for item in queue or []:
                if datetime.fromisoformat(item["created_at"]) < self._since:
                    continue  # not from this replay: leave it to the person
                if not set(item["review_reasons"]) <= _ROUTINE_REVIEW:
                    continue
                if now - first_seen.setdefault(item["id"], now) < _REVIEW_DELAY:
                    continue
                if allowance < 1:
                    break
                allowance -= 1
                approved = await self._request(
                    "POST",
                    f"/requests/{item['id']}/approve",
                    user=self._coordinator,
                    json={"version": item["version"]},
                )
                if approved is not None:
                    self.tally.approved += 1

    # --- volunteers ---------------------------------------------------------------------

    async def _volunteer(self, number: int, user: uuid.UUID) -> None:
        rng = random.Random(f"{self.scenario.seed}:{number}")  # noqa: S311 - a story, not a secret
        me = await self._request("GET", "/volunteers/me", user=user)
        if me is None or me["lat"] is None:
            return
        worker = _Volunteer(
            user=user,
            at=(me["lat"], me["lng"]),
            kmh=max((_KMH.get(c, _WALKING_KMH) for c in me["capabilities"]), default=_WALKING_KMH),
        )
        if not await self._pause(rng.uniform(0, 30 * _MINUTE)):
            return
        await self._report_position(worker, worker.at, is_available=True)

        while not self._done.is_set():
            nearby = await self._request(
                "GET",
                "/requests/nearby",
                user=user,
                params={"lat": worker.at[0], "lng": worker.at[1], "radius": _SEARCH_RADIUS_M},
            )
            if not nearby:
                if not await self._pause(rng.uniform(5, 15) * _MINUTE):
                    return
                continue
            # One of the most urgent few, so that not everyone rushes to the same door.
            task = rng.choice(nearby[:3])
            path = f"/requests/{task['id']}/claim"
            if await self._request("POST", path, user=user) is None:
                await self._pause(_MINUTE)
                continue
            self.tally.claimed += 1
            await self._carry_out(worker, task, rng)

    async def _carry_out(
        self, worker: "_Volunteer", task: dict[str, Any], rng: random.Random
    ) -> None:
        async def report(status: str) -> bool:
            path = f"/requests/{task['id']}/status"
            body = {"status": status}
            return await self._request("POST", path, user=worker.user, json=body) is not None

        if not await self._pause(rng.uniform(3, 10) * _MINUTE) or not await report("en_route"):
            return

        start, goal = worker.at, (task["lat"], task["lng"])
        journey = max(_MINUTE, _km(start, goal) / worker.kmh * 3600)
        left = self.sim_seconds + journey
        while (remaining := left - self.sim_seconds) > 0:
            gap = _LOCATION_EVERY_REAL_SECONDS * self.speed
            if not await self._pause(min(remaining, gap)):
                return
            share = 1 - max(0.0, left - self.sim_seconds) / journey
            here = (
                start[0] + (goal[0] - start[0]) * share,
                start[1] + (goal[1] - start[1]) * share,
            )
            await self._report_position(worker, here)
        worker.at = goal

        if not await report("on_site"):
            return
        if not await self._pause(rng.uniform(10, 30) * _MINUTE):
            return
        if rng.random() < 0.04:
            await report("unreachable")
        elif await report("resolved"):
            self.tally.resolved += 1

    async def _report_position(
        self,
        worker: "_Volunteer",
        here: tuple[float, float],
        is_available: bool | None = None,
    ) -> None:
        now = time.monotonic()
        if is_available is None and now - worker.reported < _LOCATION_EVERY_REAL_SECONDS:
            return
        worker.reported = now
        body: dict[str, Any] = {"lat": round(here[0], 6), "lng": round(here[1], 6)}
        if is_available is not None:
            body["is_available"] = is_available
        await self._request("POST", "/volunteers/me/location", user=worker.user, json=body)

    # --- camps --------------------------------------------------------------------------

    async def _fill_camps(self) -> None:
        rng = random.Random(f"{self.scenario.seed}:camps")  # noqa: S311
        camps = await self._request("GET", "/camps", user=self._coordinator)
        open_camps = [camp for camp in camps or [] if camp["is_open"]]
        if not open_camps:
            return

        occupancy: dict[str, int] = {}
        pull: dict[str, float] = {}
        arriving: dict[str, float] = {}
        for camp in open_camps:
            # The evening before: each camp starts fairly empty.
            start = int(camp["capacity"] * rng.uniform(0.08, 0.35))
            await self._set_camp(camp["id"], {"occupancy": start})
            occupancy[camp["id"]] = start
            pull[camp["id"]] = rng.uniform(0.5, 1.6)
            arriving[camp["id"]] = 0.0

        turn = 0
        while await self._pause(_CAMP_UPDATE_EVERY / len(open_camps)):
            camp = open_camps[turn % len(open_camps)]
            turn += 1
            key, capacity = camp["id"], camp["capacity"]
            mm = rain_mm_per_hour(self.sim_seconds) * _CAMP_UPDATE_EVERY / 3600
            arriving[key] += capacity * _CAMP_FILL_PER_MM * mm * pull[key]
            newcomers = min(int(arriving[key]), capacity - occupancy[key])
            if newcomers > 0:
                arriving[key] -= newcomers
                occupancy[key] += newcomers
                await self._set_camp(key, {"occupancy_delta": newcomers})

    async def _set_camp(self, camp_id: str, change: dict[str, int]) -> None:
        await self._request("PATCH", f"/camps/{camp_id}", user=self._coordinator, json=change)


@dataclass
class _Volunteer:
    user: uuid.UUID
    at: tuple[float, float]
    kmh: float
    reported: float = -_LOCATION_EVERY_REAL_SECONDS
