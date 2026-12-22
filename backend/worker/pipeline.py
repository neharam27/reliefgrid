"""Processing one raw message, safely under redelivery, crashes and bad input."""

import uuid
from collections.abc import Awaitable, Callable
from enum import StrEnum
from typing import Any

import structlog
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert

from ai.dedup import DEDUP_LOCK, PRECISE_SOURCES, find_match, join_cluster
from ai.geocoding.gazetteer import in_service_area
from ai.routing import route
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
    on_step = _step_publisher(resources, message)
    await on_step("received", {})
    analysis = await interpret(resources, message, on_step)
    settings = resources.settings
    fields = analysis.fields

    async with resources.sessions() as session:
        match = None
        if analysis.embedding is not None:
            # Reports of one incident arrive in bursts. Without this, workers handling two of them
            # at once would each look for a match before the other had committed, and neither
            # would find it. The lock is held to the commit, and the slow part (the model call)
            # is already behind us, so the wait is short.
            await session.execute(select(func.pg_advisory_xact_lock(DEDUP_LOCK)))
            match = await find_match(
                session,
                embedding=analysis.embedding,
                lat=analysis.lat,
                lng=analysis.lng,
                phone=fields.get("contact_phone"),
                pinned=fields.get("geocode_source") in PRECISE_SOURCES,
                threshold=settings.dedup_similarity,
                area_threshold=settings.dedup_area_similarity,
                radius_m=settings.dedup_radius_m,
                window_hours=settings.dedup_window_hours,
            )
        await on_step(
            "deduped",
            {"duplicate": match is not None, "similarity": match and round(match.similarity, 2)},
        )

        routing = route(
            urgency=analysis.urgency,
            ai_confidence=analysis.extraction.confidence,
            geocode_confidence=fields.get("geocode_confidence"),
            has_location=analysis.geocode is not None,
            has_needs=bool(analysis.extraction.need_types),
            possible_duplicate=match is not None,
            possible_spam=fields["is_spam"],
            outside_area=analysis.geocode is not None
            and not in_service_area(analysis.geocode.lat, analysis.geocode.lng),
        )
        values = fields | {
            "status": routing.status,
            "review_reasons": routing.review_reasons,
            "is_primary": match is None,
        }

        created_id = await session.scalar(
            insert(HelpRequest)
            .values(raw_message_id=message.id, trace_id=message.trace_id, **values)
            .on_conflict_do_nothing(index_elements=[HelpRequest.raw_message_id])
            .returning(HelpRequest.id)
        )
        await session.execute(
            update(RawMessage)
            .where(RawMessage.id == message.id)
            .values(processing_status=ProcessingStatus.PROCESSED, last_error=None)
        )
        events: list[Event] = []
        if created_id is not None:
            if match is not None:
                cluster_id = await join_cluster(session, match)
                await session.execute(
                    update(HelpRequest)
                    .where(HelpRequest.id == created_id)
                    .values(cluster_id=cluster_id)
                )
            audit.record(
                session,
                entity_id=created_id,
                action="created",
                after={
                    "status": routing.status,
                    "urgency": analysis.urgency,
                    "duplicate_of": None if match is None else str(match.request_id),
                },
                trace_id=message.trace_id,
            )
            await session.flush()
            session.expire_all()
            request = await session.get_one(HelpRequest, created_id)
            events.append(request_event("request.created", request))
            if match is not None:
                # The cluster's primary now has more members: tell the dashboards.
                primary = await session.get_one(HelpRequest, match.request_id)
                events.append(request_event("request.updated", primary))
        await session.commit()

    await on_step("routed", {"status": routing.status.value, "reasons": routing.review_reasons})
    if not events:
        return Outcome.DUPLICATE
    for event in events:
        await publish(resources.redis, event)
    log.info("worker.request_created", request_id=str(created_id))
    return Outcome.PROCESSED


def _step_publisher(
    resources: Resources, message: RawMessage
) -> Callable[[str, dict[str, Any]], Awaitable[None]]:
    """Tells the demo simulator how far a message has got. Does nothing outside demo mode."""

    async def publish_step(step: str, detail: dict[str, Any]) -> None:
        if not resources.settings.demo_mode:
            return
        await publish(
            resources.redis,
            Event(
                type="pipeline.step",
                trace_id=message.trace_id,
                audience=["coordinator", "admin"],
                data={"raw_message_id": str(message.id), "step": step, "detail": detail},
            ),
        )

    return publish_step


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
