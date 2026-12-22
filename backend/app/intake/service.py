"""Durable write first, then enqueue. A lost enqueue is recovered by the sweeper."""

import asyncio
import uuid
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import HelpRequest, IntakeChannel, ProcessingStatus, RawMessage, RequestStatus
from app.errors import NotFoundError
from app.intake.schemas import IntakeStatus, PublicStatus
from app.intake.tracking import new_tracking_code
from app.metrics import ENQUEUE_FAILURES, ENQUEUE_SKIPPED, INTAKE_MESSAGES
from app.queue.sqs import SQSQueue

log = structlog.get_logger(__name__)

ENQUEUE_TIMEOUT_SECONDS = 2.0


async def enqueue(queue: SQSQueue, message_id: uuid.UUID, trace_id: str | None) -> bool:
    """Never raises: the message is already safe in Postgres.

    False means it was not enqueued, and the sweeper will do it. While the queue is known to be
    down the attempt is skipped, so the report is not held up by the connection timeout.
    """
    breaker = queue.enqueue_breaker
    if not breaker.allow():
        ENQUEUE_SKIPPED.inc()
        return False
    try:
        await asyncio.wait_for(queue.send(message_id, trace_id), ENQUEUE_TIMEOUT_SECONDS)
    except Exception:
        breaker.failed()
        ENQUEUE_FAILURES.inc()
        log.warning("intake.enqueue_failed", raw_message_id=str(message_id), exc_info=True)
        return False
    breaker.succeeded()
    return True


async def _store(session: AsyncSession, values: dict[str, Any]) -> RawMessage | None:
    """Inserts and commits. None means the idempotency key was already used."""
    for attempt in range(3):
        statement = (
            insert(RawMessage)
            .values(**values, tracking_code=new_tracking_code())
            .on_conflict_do_nothing(index_elements=[RawMessage.idempotency_key])
            .returning(RawMessage)
        )
        try:
            message = (await session.scalars(statement)).one_or_none()
        except IntegrityError:
            # A tracking code collision (one in 2^40). Draw another.
            await session.rollback()
            if attempt == 2:
                raise
            continue
        await session.commit()
        return message
    raise AssertionError("unreachable")


async def accept(
    session: AsyncSession,
    queue: SQSQueue,
    *,
    channel: IntakeChannel,
    body: str,
    sender_phone: str | None,
    form_payload: dict[str, Any] | None,
    idempotency_key: str | None,
    trace_id: str | None,
) -> tuple[RawMessage, bool]:
    """Returns the stored message and whether this call created it."""
    # Keys are per channel, so a form key can never collide with a gateway's message id.
    key = f"{channel.value}:{idempotency_key}" if idempotency_key else None
    message = await _store(
        session,
        {
            "channel": channel,
            "body": body,
            "sender_phone": sender_phone,
            "form_payload": form_payload,
            "idempotency_key": key,
            "trace_id": trace_id,
        },
    )
    if message is None:
        original = await session.scalar(select(RawMessage).where(RawMessage.idempotency_key == key))
        assert original is not None  # noqa: S101 - the conflict proves it exists
        return original, False

    INTAKE_MESSAGES.labels(channel.value).inc()
    await enqueue(queue, message.id, trace_id)
    return message, True


_PUBLIC_STATUS: dict[RequestStatus, PublicStatus] = {
    RequestStatus.NEEDS_REVIEW: "in_review",
    RequestStatus.OPEN: "open",
    RequestStatus.CLAIMED: "claimed",
    RequestStatus.EN_ROUTE: "en_route",
    RequestStatus.ON_SITE: "on_site",
    RequestStatus.RESOLVED: "resolved",
    RequestStatus.UNREACHABLE: "could_not_reach",
    RequestStatus.REJECTED: "closed",
    RequestStatus.MERGED: "closed",
}


async def public_status(session: AsyncSession, message_id: uuid.UUID) -> IntakeStatus:
    message = await session.get(RawMessage, message_id)
    if message is None:
        raise NotFoundError("No report with that tracking id.")
    request = await session.scalar(
        select(HelpRequest).where(HelpRequest.raw_message_id == message.id)
    )

    if request is None:
        # A failed message is waiting for a person, which to the reporter is review.
        by_processing: dict[ProcessingStatus, PublicStatus] = {
            ProcessingStatus.PENDING: "received",
            ProcessingStatus.PROCESSING: "processing",
            ProcessingStatus.PROCESSED: "processing",
            ProcessingStatus.FAILED: "in_review",
        }
        status = by_processing[message.processing_status]
        updated_at = message.received_at
    else:
        # A duplicate report is being handled through the request it was merged into.
        if request.status is RequestStatus.MERGED and request.cluster_id is not None:
            primary = await session.scalar(
                select(HelpRequest).where(
                    HelpRequest.cluster_id == request.cluster_id, HelpRequest.is_primary
                )
            )
            request = primary or request
        status = _PUBLIC_STATUS[request.status]
        updated_at = request.updated_at

    return IntakeStatus(
        tracking_code=message.tracking_code,
        status=status,
        received_at=message.received_at,
        updated_at=updated_at,
    )
