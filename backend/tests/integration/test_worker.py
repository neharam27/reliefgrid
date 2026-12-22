"""Worker and sweeper against a real database and queue: nothing lost, nothing doubled."""

import asyncio
import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db.models import (
    AuditEvent,
    HelpRequest,
    IntakeChannel,
    ProcessingStatus,
    RawMessage,
    RequestStatus,
    UrgencyLevel,
    UserRole,
)
from app.realtime.pubsub import CHANNEL
from app.resources import Resources
from tests import factories
from tests.conftest import RoleHeaders
from worker import sweeper
from worker.main import Worker, retry_delay
from worker.pipeline import Outcome, process_message
from worker.sweeper import sweep

FORM = {
    "phone": "+919000000042",
    "description": "Water at chest level, two elderly people upstairs",
    "location_text": "3rd Street, Velachery",
    "people_count": 2,
    "vulnerable": ["elderly"],
}


@pytest.fixture
def resources(app: FastAPI, clean_state: None) -> Resources:
    found: Resources = app.state.resources
    return found


async def _requests(db: AsyncSession) -> list[HelpRequest]:
    query = select(HelpRequest).execution_options(populate_existing=True)
    return list(await db.scalars(query))


async def _reload(db: AsyncSession, message: RawMessage) -> RawMessage:
    await db.refresh(message)
    return message


def _ago(**duration: float) -> datetime:
    return datetime.now(UTC) - timedelta(**duration)


async def test_form_report_becomes_a_critical_request_in_review_with_one_trace_id(
    client: httpx.AsyncClient, resources: Resources, db: AsyncSession
) -> None:
    pubsub = resources.redis.pubsub()
    await pubsub.subscribe(CHANNEL)
    await client.post("/api/v1/intake/form", json=FORM, headers={"X-Trace-Id": "journey-0001"})

    assert await Worker(resources).run_once() == [Outcome.PROCESSED]

    [request] = await _requests(db)
    assert request.status is RequestStatus.NEEDS_REVIEW
    assert request.area == "Velachery"
    assert request.lat == pytest.approx(12.9815, abs=0.001)
    assert request.lng == pytest.approx(80.218, abs=0.001)
    assert request.geocode_confidence == pytest.approx(0.75)
    assert request.people_count == 2
    assert request.vulnerable == ["elderly"]
    assert request.urgency is UrgencyLevel.CRITICAL
    assert request.urgency_reasons[0] == "R2: water at chest level or above"
    # Chest-deep water is critical; no need was named, so the reading is not confident either.
    assert request.review_reasons == ["critical", "low_ai_confidence"]
    assert request.trace_id == "journey-0001"
    audit = await db.scalar(select(AuditEvent))
    assert audit is not None
    assert (audit.action, audit.trace_id, audit.actor_id) == ("created", "journey-0001", None)

    events: list[dict[str, Any]] = []
    for _ in range(40):
        received = await pubsub.get_message(ignore_subscribe_messages=True, timeout=0.5)
        if received:
            events.append(json.loads(received["data"]))
        if any(e["type"] == "request.created" for e in events):
            break
    await pubsub.aclose()
    # In demo mode each pipeline step is announced too, for the SMS simulator.
    steps = [e["data"]["step"] for e in events if e["type"] == "pipeline.step"]
    assert steps == ["received", "extracted", "geocoded", "scored", "deduped", "routed"]
    [event] = [e for e in events if e["type"] == "request.created"]
    assert event["trace_id"] == "journey-0001"
    assert event["audience"] == ["coordinator"]
    assert await resources.queue.receive(wait_seconds=0) == []


async def test_form_pin_wins_over_typed_text(resources: Resources, db: AsyncSession) -> None:
    message = await factories.make_raw_message(
        db,
        channel=IntakeChannel.WEB_FORM,
        form_payload=FORM | {"lat": 13.085, "lng": 80.2101},
    )
    await db.commit()
    await process_message(resources, message.id)
    [request] = await _requests(db)
    assert (request.area, request.geocode_confidence) == ("Anna Nagar", 1.0)


@pytest.mark.parametrize(
    ("body", "area"),
    [
        ("Mudichur la thanni, 3 per, help venum", "Mudichur"),
        ("வேளச்சேரியில் தண்ணீர்", "Velachery"),
    ],
)
async def test_text_message_is_located_by_the_place_it_names(
    resources: Resources, db: AsyncSession, body: str, area: str
) -> None:
    message = await factories.make_raw_message(db, body=body)
    await db.commit()
    await process_message(resources, message.id)
    [request] = await _requests(db)
    assert request.description == body
    assert request.contact_phone == message.sender_phone
    assert request.area == area
    assert request.geocode_confidence == pytest.approx(0.75)
    assert request.lat is not None
    assert request.review_reasons == ["low_ai_confidence"]


async def test_text_message_naming_no_place_has_no_location(
    resources: Resources, db: AsyncSession
) -> None:
    message = await factories.make_raw_message(db, body="water everywhere, help venum")
    await db.commit()
    await process_message(resources, message.id)
    [request] = await _requests(db)
    assert request.location is None
    assert request.review_reasons == ["low_ai_confidence", "no_location"]


async def test_redelivery_three_times_creates_one_request(
    resources: Resources, db: AsyncSession
) -> None:
    message = await factories.make_raw_message(db)
    await db.commit()
    for _ in range(3):
        await resources.queue.send(message.id, None)

    outcomes: list[Outcome] = []
    for _ in range(3):
        outcomes += await Worker(resources).run_once()

    assert outcomes.count(Outcome.PROCESSED) == 1
    assert set(outcomes) <= {Outcome.PROCESSED, Outcome.DUPLICATE, Outcome.BUSY}
    assert len(await _requests(db)) == 1


@pytest.mark.parametrize("attempt", range(10))
async def test_redelivery_concurrent_processing_creates_one_request(
    resources: Resources, db: AsyncSession, attempt: int
) -> None:
    message = await factories.make_raw_message(db)
    await db.commit()
    outcomes = await asyncio.gather(
        process_message(resources, message.id), process_message(resources, message.id)
    )
    assert outcomes.count(Outcome.PROCESSED) == 1
    assert len(await _requests(db)) == 1


async def test_unknown_message_id_is_discarded(resources: Resources) -> None:
    await resources.queue.send(uuid.uuid4(), None)
    assert await Worker(resources).run_once() == [Outcome.ORPHAN]
    assert await resources.queue.receive(wait_seconds=0) == []


async def test_sweeper_recovers_a_message_that_was_never_enqueued(
    resources: Resources, db: AsyncSession
) -> None:
    message = await factories.make_raw_message(db, received_at=_ago(minutes=3))
    await db.commit()

    assert (await sweep(resources)).requeued == 1
    assert await Worker(resources).run_once() == [Outcome.PROCESSED]
    assert (await _reload(db, message)).processing_status is ProcessingStatus.PROCESSED
    assert len(await _requests(db)) == 1


async def test_sweeper_tries_again_after_the_queue_was_unreachable(
    resources: Resources, db: AsyncSession, settings: Settings
) -> None:
    message = await factories.make_raw_message(db, received_at=_ago(minutes=3))
    await db.commit()
    cut_off = Resources.create(
        settings.model_copy(update={"queue_endpoint_url": "http://127.0.0.1:1"})
    )
    try:
        assert (await sweep(cut_off)).requeued == 0
    finally:
        await cut_off.close()

    assert (await _reload(db, message)).requeued_at is None
    assert (await sweep(resources)).requeued == 1


async def test_sweeper_leaves_fresh_and_just_requeued_messages(
    resources: Resources, db: AsyncSession
) -> None:
    await factories.make_raw_message(db)
    await factories.make_raw_message(db, received_at=_ago(minutes=10), requeued_at=_ago(seconds=5))
    await db.commit()
    assert (await sweep(resources)).requeued == 0


async def test_sweeper_recovers_a_message_stuck_in_processing(
    resources: Resources, db: AsyncSession
) -> None:
    message = await factories.make_raw_message(
        db,
        received_at=_ago(minutes=8),
        processing_status=ProcessingStatus.PROCESSING,
        processing_started_at=_ago(minutes=6),
        attempts=1,
    )
    await db.commit()

    assert (await sweep(resources)).requeued == 1
    assert await Worker(resources).run_once() == [Outcome.PROCESSED]
    assert (await _reload(db, message)).attempts == 2


async def test_a_second_copy_of_a_message_being_processed_is_dropped_and_the_sweeper_recovers_it(
    resources: Resources, db: AsyncSession
) -> None:
    # The first worker died: the row says "processing", nobody will finish it, and the queue
    # still delivers a copy to another worker.
    message = await factories.make_raw_message(
        db,
        received_at=_ago(minutes=8),
        processing_status=ProcessingStatus.PROCESSING,
        processing_started_at=_ago(seconds=30),
        attempts=1,
    )
    await db.commit()
    await resources.queue.send(message.id, None)

    assert await Worker(resources).run_once() == [Outcome.BUSY]
    # The copy is gone, so it cannot cycle back and end up in the dead-letter queue.
    assert await resources.queue.depth() == (0, 0)
    assert await resources.queue.depth(dead_letters=True) == (0, 0)

    # Once the processing timeout passes, the sweeper frees the row and the report goes through.
    message.processing_started_at = _ago(minutes=6)
    await db.commit()
    assert (await sweep(resources)).requeued == 1
    assert await Worker(resources).run_once() == [Outcome.PROCESSED]
    assert len(await _requests(db)) == 1


async def test_sweeper_gives_up_on_a_message_that_keeps_crashing_workers(
    resources: Resources, db: AsyncSession
) -> None:
    message = await factories.make_raw_message(
        db,
        received_at=_ago(minutes=30),
        processing_status=ProcessingStatus.PROCESSING,
        processing_started_at=_ago(minutes=6),
        attempts=5,
    )
    await db.commit()

    result = await sweep(resources)
    assert (result.requeued, result.given_up) == (0, 1)
    assert (await _reload(db, message)).processing_status is ProcessingStatus.FAILED


async def test_two_sweepers_enqueue_each_message_once(
    resources: Resources, db: AsyncSession
) -> None:
    for _ in range(40):
        await factories.make_raw_message(db, received_at=_ago(minutes=3))
    await db.commit()
    first, second = await asyncio.gather(sweep(resources), sweep(resources))
    assert first.requeued + second.requeued == 40


async def test_poison_message_fails_after_five_attempts_and_reaches_no_request(
    resources: Resources, db: AsyncSession
) -> None:
    # A web form whose stored payload cannot be read throws on every attempt.
    message = await factories.make_raw_message(
        db, channel=IntakeChannel.WEB_FORM, form_payload={"nonsense": True}
    )
    await db.commit()
    await resources.queue.send(message.id, "poison-trace")
    worker = Worker(resources)

    outcomes: list[Outcome] = []
    for _ in range(8):
        outcomes += await worker.run_once()
    assert outcomes == [Outcome.RETRY] * 4 + [Outcome.FAILED]

    message = await _reload(db, message)
    assert message.processing_status is ProcessingStatus.FAILED
    assert message.attempts == 5
    assert message.last_error is not None
    assert message.last_error.startswith("ValidationError")
    assert await db.scalar(select(func.count()).select_from(HelpRequest)) == 0
    # SQS moved it to the dead-letter queue, and the monitor clears it from there.
    assert await worker.handle_dead_letters(wait_seconds=2) == 1
    assert (await _reload(db, message)).processing_status is ProcessingStatus.FAILED


async def test_poison_message_is_visible_to_coordinators_and_can_be_requeued(
    client: httpx.AsyncClient,
    resources: Resources,
    db: AsyncSession,
    as_role: RoleHeaders,
) -> None:
    message = await factories.make_raw_message(
        db, channel=IntakeChannel.WEB_FORM, form_payload={"nonsense": True}
    )
    await db.commit()
    await resources.queue.send(message.id, None)
    worker = Worker(resources)
    for _ in range(5):
        await worker.run_once()
    headers = await as_role(UserRole.COORDINATOR)

    [listed] = (await client.get("/api/v1/admin/failed-messages", headers=headers)).json()
    assert (listed["id"], listed["attempts"]) == (str(message.id), 5)

    await worker.run_once()  # lets the queue move the spent message to the dead letters
    await worker.handle_dead_letters()
    retry = await client.post(f"/api/v1/admin/failed-messages/{message.id}/retry", headers=headers)
    assert retry.status_code == 202
    assert await worker.run_once() == [Outcome.RETRY]
    assert (await _reload(db, message)).attempts == 1


async def test_dead_letter_with_attempts_left_stays_pending_for_the_sweeper(
    resources: Resources, db: AsyncSession
) -> None:
    message = await factories.make_raw_message(db, attempts=1)
    await db.commit()
    # Delivered five times without ever being processed, as when the database is down.
    await resources.queue.send(message.id, None)
    for _ in range(6):
        for received in await resources.queue.receive(wait_seconds=1):
            await resources.queue.change_visibility(received.receipt_handle, 0)

    assert await Worker(resources).handle_dead_letters(wait_seconds=2) == 1
    assert (await _reload(db, message)).processing_status is ProcessingStatus.PENDING


async def test_running_worker_processes_then_stops_cleanly(
    resources: Resources, db: AsyncSession
) -> None:
    messages = [await factories.make_raw_message(db) for _ in range(25)]
    await db.commit()
    for message in messages:
        await resources.queue.send(message.id, None)

    stop = asyncio.Event()
    running = asyncio.create_task(Worker(resources).run(stop))
    for _ in range(100):
        await asyncio.sleep(0.1)
        if len(await _requests(db)) == len(messages):
            break
    stop.set()
    await asyncio.wait_for(running, timeout=5)
    assert len(await _requests(db)) == len(messages)


@pytest.mark.parametrize(
    ("received", "base", "expected"), [(1, 5, 5), (2, 5, 10), (4, 5, 40), (9, 5, 60), (3, 0, 0)]
)
def test_retry_delay_doubles_up_to_a_minute(received: int, base: int, expected: int) -> None:
    assert retry_delay(received, base) == expected


async def test_the_scheduled_run_makes_one_pass_and_returns(app_resources: Resources) -> None:
    """`--once` is what the cloud runs every minute: it must not loop."""
    await asyncio.wait_for(sweeper._once(app_resources, asyncio.Event()), timeout=30)
