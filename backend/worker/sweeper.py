"""Rescues messages that fell through:  python -m worker.sweeper

Covers a failed enqueue, a queue that lost its contents and a worker that died mid-task.
Several sweepers can run at once.

With --once it makes a single pass and exits. That is how the cloud runs it: a scheduled task
every minute, so nothing is paid for between passes.
"""

import asyncio
import sys
import uuid
from dataclasses import dataclass
from datetime import timedelta

import structlog
from sqlalchemy import case, cast, func, select, update

from app.db.models import ProcessingStatus, RawMessage
from app.db.models.enums import PROCESSING_STATUS
from app.intake.service import enqueue
from app.metrics import SWEEPER_REQUEUED
from app.resources import Resources
from worker.pipeline import publish_failure
from worker.runtime import pause, run_service

BATCH_SIZE = 500

log = structlog.get_logger(__name__)


@dataclass(frozen=True)
class SweepResult:
    requeued: int
    given_up: int


async def _reset_stuck(resources: Resources) -> list[tuple[uuid.UUID, str | None]]:
    """Frees messages whose worker vanished. Returns those that are out of attempts."""
    settings = resources.settings
    timeout = timedelta(seconds=settings.sweeper_processing_timeout_seconds)
    stuck = (
        select(RawMessage.id)
        .where(
            RawMessage.processing_status == ProcessingStatus.PROCESSING,
            RawMessage.processing_started_at < func.now() - timeout,
        )
        .limit(BATCH_SIZE)
        .with_for_update(skip_locked=True)
    )
    exhausted = RawMessage.attempts >= settings.max_attempts
    async with resources.sessions() as session:
        rows = await session.execute(
            update(RawMessage)
            .where(RawMessage.id.in_(stuck))
            .values(
                processing_status=cast(
                    case(
                        (exhausted, ProcessingStatus.FAILED.value),
                        else_=ProcessingStatus.PENDING.value,
                    ),
                    PROCESSING_STATUS,
                ),
                processing_started_at=None,
                requeued_at=None,
                last_error=case(
                    (exhausted, "Gave up: processing never finished"), else_=RawMessage.last_error
                ),
            )
            .returning(RawMessage.id, RawMessage.trace_id, RawMessage.processing_status)
        )
        given_up = [
            (message_id, trace_id)
            for message_id, trace_id, status in rows
            if status is ProcessingStatus.FAILED
        ]
        await session.commit()
    return given_up


async def _reserve_overdue(resources: Resources) -> list[tuple[uuid.UUID, str | None]]:
    """Stamps the messages this sweeper will enqueue, so no other sweeper takes them."""
    age = timedelta(seconds=resources.settings.sweeper_pending_age_seconds)
    overdue = (
        select(RawMessage.id)
        .where(
            RawMessage.processing_status == ProcessingStatus.PENDING,
            func.coalesce(RawMessage.requeued_at, RawMessage.received_at) < func.now() - age,
        )
        .order_by(RawMessage.received_at)
        .limit(BATCH_SIZE)
        .with_for_update(skip_locked=True)
    )
    async with resources.sessions() as session:
        rows = await session.execute(
            update(RawMessage)
            .where(RawMessage.id.in_(overdue))
            .values(requeued_at=func.now())
            .returning(RawMessage.id, RawMessage.trace_id)
        )
        reserved = [(message_id, trace_id) for message_id, trace_id in rows]
        await session.commit()
    return reserved


async def sweep(resources: Resources) -> SweepResult:
    given_up = await _reset_stuck(resources)
    for message_id, trace_id in given_up:
        await publish_failure(resources, message_id, trace_id)

    # Enqueued only after the commit above, so a worker never sees the old state.
    requeued = 0
    failed_to_send: list[uuid.UUID] = []
    for message_id, trace_id in await _reserve_overdue(resources):
        if await enqueue(resources.queue, message_id, trace_id):
            requeued += 1
        else:
            failed_to_send.append(message_id)
    if failed_to_send:
        async with resources.sessions() as session:
            await session.execute(
                update(RawMessage).where(RawMessage.id.in_(failed_to_send)).values(requeued_at=None)
            )
            await session.commit()

    SWEEPER_REQUEUED.inc(requeued)
    if requeued or given_up:
        log.info("sweeper.swept", requeued=requeued, given_up=len(given_up))
    return SweepResult(requeued=requeued, given_up=len(given_up))


async def _main(resources: Resources, stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            await sweep(resources)
        except Exception:
            log.warning("sweeper.failed", exc_info=True)
        await pause(stop, resources.settings.sweeper_interval_seconds)


async def _once(resources: Resources, stop: asyncio.Event) -> None:
    await sweep(resources)


if __name__ == "__main__":
    run_service("sweeper", _once if "--once" in sys.argv[1:] else _main)
