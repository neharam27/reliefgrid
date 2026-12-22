"""Starting a replay, watching it, and clearing away the one before."""

import asyncio
import contextlib
import secrets
import time
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

import httpx
import structlog
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ai.dedup import DEDUP_LOCK
from app.auth.jwt import create_access_token
from app.config import Settings
from app.db.models import (
    HelpRequest,
    IntakeChannel,
    RawMessage,
    RequestCluster,
    TaskUpdate,
    User,
    UserRole,
    VolunteerProfile,
)
from app.demo.replay import scenario as scenarios
from app.demo.replay.driver import KEY_PREFIX, Replay
from app.demo.replay.schemas import ReplayStart, ReplayStatus
from app.demo.replay.state import ReplayStore
from app.errors import ConflictError
from app.realtime.pubsub import Event, publish
from app.resources import Resources

log = structlog.get_logger(__name__)

COORDINATOR_LOGIN = "coord@demo"
VOLUNTEERS = 25
_REPORT_SECONDS = 1.0
_TOKEN_REUSE_SECONDS = 600

Report = Callable[[ReplayStatus], Awaitable[None]]


class Tokens:
    """Access tokens for the demo accounts the replay speaks for."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._issued: dict[uuid.UUID, tuple[float, str]] = {}

    def __call__(self, user_id: uuid.UUID) -> str:
        # The wall clock, because that is what a token's expiry is measured by. A computer that
        # sleeps mid-replay stops the monotonic clock but not the token's lifetime.
        now = time.time()
        issued = self._issued.get(user_id)
        if issued is None or now - issued[0] > _TOKEN_REUSE_SECONDS:
            issued = (now, create_access_token(user_id, self._settings))
            self._issued[user_id] = issued
        return issued[1]


async def clear_previous(session: AsyncSession) -> int:
    """Deletes the requests that earlier replays created, and nothing else.

    Without this the second night's reports would all look like duplicates of the first's.
    The audit log is left as it is.
    """
    ours = select(RawMessage.id).where(
        or_(*(RawMessage.idempotency_key.like(f"{c.value}:{KEY_PREFIX}%") for c in IntakeChannel))
    )
    requests = select(HelpRequest.id).where(HelpRequest.raw_message_id.in_(ours))

    # The worker may still be busy with the last night. Holding its grouping lock and the
    # messages themselves means no request can appear between one delete and the next.
    await session.execute(select(func.pg_advisory_xact_lock(DEDUP_LOCK)))
    await session.execute(ours.with_for_update())

    clusters = list(
        await session.scalars(
            select(HelpRequest.cluster_id)
            .where(HelpRequest.id.in_(requests), HelpRequest.cluster_id.is_not(None))
            .distinct()
        )
    )
    emptied = []
    for cluster_id in clusters:
        # A real report can have joined a replayed one. It keeps a cluster of its own.
        others = list(
            await session.scalars(
                select(HelpRequest)
                .where(HelpRequest.cluster_id == cluster_id, HelpRequest.id.not_in(requests))
                .order_by(HelpRequest.created_at)
            )
        )
        if not others:
            emptied.append(cluster_id)
            continue
        cluster = await session.get_one(RequestCluster, cluster_id)
        if cluster.primary_request_id not in {r.id for r in others}:
            others[0].is_primary = True
            cluster.primary_request_id = others[0].id
        cluster.member_count = len(others)
    await session.flush()

    await session.execute(delete(TaskUpdate).where(TaskUpdate.request_id.in_(requests)))
    await session.execute(
        update(HelpRequest).where(HelpRequest.id.in_(requests)).values(cluster_id=None)
    )
    if emptied:
        await session.execute(delete(RequestCluster).where(RequestCluster.id.in_(emptied)))
    removed = await session.execute(
        delete(HelpRequest).where(HelpRequest.id.in_(requests)).returning(HelpRequest.id)
    )
    count = len(removed.all())
    await session.execute(delete(RawMessage).where(RawMessage.id.in_(ours)))
    await session.commit()
    return count


async def accounts(session: AsyncSession) -> tuple[uuid.UUID, list[uuid.UUID]]:
    """The demo coordinator and volunteers. Raises if the demo data has not been loaded."""
    coordinator = await session.scalar(select(User.id).where(User.email == COORDINATOR_LOGIN))
    volunteers = list(
        await session.scalars(
            select(User.id)
            .join(VolunteerProfile, VolunteerProfile.user_id == User.id)
            .where(User.role == UserRole.VOLUNTEER, User.is_active, User.email.like("%@demo"))
            .order_by(User.email)
            .limit(VOLUNTEERS)
        )
    )
    if coordinator is None or not volunteers:
        raise ConflictError("Load the demo data first (scripts.seed).")
    return coordinator, volunteers


def plan(options: ReplayStart) -> tuple[scenarios.Scenario, ReplayStatus]:
    seed = secrets.randbelow(2**31) if options.seed is None else options.seed
    night = scenarios.generate(options.count, seed)
    width = scenarios.NIGHT_SECONDS / scenarios.CURVE_BUCKETS
    status = ReplayStatus(
        state="running",
        run_id=secrets.token_hex(6),
        seed=seed,
        count=options.count,
        speed=options.speed,
        started_at=datetime.now(UTC),
        duration_seconds=scenarios.NIGHT_SECONDS,
        curve=night.curve(),
        rain=[
            round(scenarios.rain_mm_per_hour((i + 0.5) * width), 1)
            for i in range(scenarios.CURVE_BUCKETS)
        ],
    )
    return night, status


async def announce(resources: Resources, status: ReplayStatus) -> None:
    await ReplayStore(resources.redis).save(status)
    await publish(
        resources.redis,
        Event(
            type="replay.progress",
            trace_id=None,
            audience=["coordinator", "admin"],
            # The curve does not change, so dashboards fetch it once.
            data=status.model_dump(mode="json", exclude={"curve", "rain"}),
        ),
    )


async def play(
    resources: Resources,
    client: httpx.AsyncClient,
    night: scenarios.Scenario,
    status: ReplayStatus,
    report: Report | None = None,
) -> ReplayStatus:
    """Runs a planned replay to its end. The caller must already hold the lock."""
    store = ReplayStore(resources.redis)
    run_id = status.run_id
    assert run_id is not None  # noqa: S101 - plan() always sets it
    runner: Replay | None = None
    task: asyncio.Task[None] | None = None
    try:
        async with resources.sessions() as session:
            cleared = await clear_previous(session)
            coordinator, volunteers = await accounts(session)
        log.info("replay.started", run_id=run_id, seed=status.seed, cleared=cleared)
        # The first report of the night, sent once the last one's requests are gone.
        await announce(resources, status)
        runner = Replay(
            client,
            night,
            speed=status.speed,
            run_id=run_id,
            webhook_secret=resources.settings.webhook_secret.get_secret_value(),
            token_for=Tokens(resources.settings),
            coordinator_id=coordinator,
            volunteer_ids=volunteers,
        )
        task = asyncio.create_task(runner.run())
        while not task.done():
            await asyncio.wait({task}, timeout=_REPORT_SECONDS)
            if await store.stop_requested(run_id):
                runner.stop()
            status.sim_seconds = runner.sim_seconds
            status.sent = runner.tally.sent
            status.failed = runner.tally.failed
            status.approved = runner.tally.approved
            status.claimed = runner.tally.claimed
            status.resolved = runner.tally.resolved
            if not task.done():
                await store.keep(run_id)
                await announce(resources, status)
                if report:
                    await report(status)
        await task
        status.state = "stopped" if runner.stopped else "finished"
    except asyncio.CancelledError:
        status.state = "stopped"
        raise
    except Exception:
        log.exception("replay.failed", run_id=run_id)
        status.state = "failed"
    finally:
        if runner is not None and task is not None and not task.done():
            runner.stop()
            with contextlib.suppress(Exception):
                await task
        await announce(resources, status)
        await store.release(run_id)
    log.info("replay.ended", run_id=run_id, state=status.state, sent=status.sent)
    return status
