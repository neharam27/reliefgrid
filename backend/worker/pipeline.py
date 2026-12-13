"""Processing one raw message, safely under redelivery, crashes and bad input."""

import uuid
from enum import StrEnum

import structlog
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert

from app.audit import service as audit
from app.db.models import HelpRequest, ProcessingStatus, RawMessage
from app.realtime.pubsub import Event, publish, request_event
from app.resources import Resources
from worker.interpret import interpret

_MAX_ERROR_LENGTH = 500

log = structlog.get_logger(__name__)


class Outcome(StrEnum):
    PROCESSED = "processed"
    DUPLICATE = "duplicate"  # already handled: nothing to do
    BUSY = "busy"  # another worker has it
    RETRY = "retry"  # failed, will be tried again
    FAILED = "failed"  # out of attempts: needs a person
    ORPHAN = "orphan"  # no such message


FINISHED = {Outcome.PROCESSED, Outcome.DUPLICATE, Outcome.ORPHAN}


async def process_message(resources: Resources, message_id: uuid.UUID) -> Outcome:
    message = await _claim(resources, message_id)
    if message is None:
        return await _why_not_claimed(resources, message_id)

    structlog.contextvars.bind_contextvars(
        trace_id=message.trace_id, raw_message_id=str(message.id)
    )
    try:
        return await _create_request(resources, message)
    except Exception as error:
        # The type only: an error message can quote what the person wrote.
        log.error(
            "worker.processing_failed", attempt=message.attempts, error_type=type(error).__name__
        )
        return await _record_failure(resources, message, error)


async def _claim(resources: Resources, message_id: uuid.UUID) -> RawMessage | None:
    """Committed on its own, so the attempt is counted even if processing then crashes."""
    async with resources.sessions() as session:
        claimed = await session.scalars(
            update(RawMessage)
            .where(
                RawMessage.id == message_id,
                RawMessage.processing_status == ProcessingStatus.PENDING,
            )
            .values(
                processing_status=ProcessingStatus.PROCESSING,
                attempts=RawMessage.attempts + 1,
                processing_started_at=func.now(),
            )
            .returning(RawMessage)
        )
        message = claimed.one_or_none()
        await session.commit()
        return message


async def _why_not_claimed(resources: Resources, message_id: uuid.UUID) -> Outcome:
    async with resources.sessions() as session:
        status = await session.scalar(
            select(RawMessage.processing_status).where(RawMessage.id == message_id)
        )
    if status is None:
        return Outcome.ORPHAN
    if status is ProcessingStatus.PROCESSED:
        return Outcome.DUPLICATE
    if status is ProcessingStatus.FAILED:
        return Outcome.FAILED
    return Outcome.BUSY


async def _create_request(resources: Resources, message: RawMessage) -> Outcome:
    """The request, its audit entry and the message's status commit together or not at all."""
    fields = interpret(message)
    async with resources.sessions() as session:
        created_id = await session.scalar(
            insert(HelpRequest)
            .values(raw_message_id=message.id, trace_id=message.trace_id, **fields)
            .on_conflict_do_nothing(index_elements=[HelpRequest.raw_message_id])
            .returning(HelpRequest.id)
        )
        await session.execute(
            update(RawMessage)
            .where(RawMessage.id == message.id)
            .values(processing_status=ProcessingStatus.PROCESSED, last_error=None)
        )
        event = None
        if created_id is not None:
            audit.record(
                session,
                entity_id=created_id,
                action="created",
                after={"status": fields["status"], "urgency": fields["urgency"]},
                trace_id=message.trace_id,
            )
            request = await session.get_one(HelpRequest, created_id)
            event = request_event("request.created", request)
        await session.commit()

    if event is None:
        return Outcome.DUPLICATE
    await publish(resources.redis, event)
    log.info("worker.request_created", request_id=str(created_id))
    return Outcome.PROCESSED


async def _record_failure(resources: Resources, message: RawMessage, error: Exception) -> Outcome:
    exhausted = message.attempts >= resources.settings.max_attempts
    status = ProcessingStatus.FAILED if exhausted else ProcessingStatus.PENDING
    async with resources.sessions() as session:
        await session.execute(
            update(RawMessage)
            .where(RawMessage.id == message.id)
            .values(
                processing_status=status,
                processing_started_at=None,
                last_error=f"{type(error).__name__}: {error}"[:_MAX_ERROR_LENGTH],
            )
        )
        await session.commit()
    if exhausted:
        await publish_failure(resources, message.id, message.trace_id)
    return Outcome.FAILED if exhausted else Outcome.RETRY


async def publish_failure(
    resources: Resources, message_id: uuid.UUID, trace_id: str | None
) -> None:
    await publish(
        resources.redis,
        Event(
            type="intake.failed",
            trace_id=trace_id,
            audience=["coordinator", "admin"],
            data={"raw_message_id": str(message_id)},
        ),
    )
