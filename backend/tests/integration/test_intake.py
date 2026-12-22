"""Intake: stored before anything else, idempotent, signed, limited and private."""

import json
import re
import uuid
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db.models import IntakeChannel, ProcessingStatus, RawMessage, RequestStatus
from app.intake import signing
from app.main import create_app
from app.metrics import ENQUEUE_SKIPPED
from tests import factories

FORM = {
    "phone": "+91 90000 00042",
    "description": "Water at chest level, two elderly people upstairs",
    "location_text": "3rd Street, Velachery",
    "people_count": 2,
}


async def _count(db: AsyncSession) -> int:
    return await db.scalar(select(func.count()).select_from(RawMessage)) or 0


def _signed(payload: dict[str, Any], settings: Settings) -> dict[str, Any]:
    body = json.dumps(payload).encode()
    signature = signing.sign(body, settings.webhook_secret.get_secret_value())
    return {
        "content": body,
        "headers": {signing.SIGNATURE_HEADER: signature, "Content-Type": "application/json"},
    }


def _sms(message_id: str = "gw-1", sender: str = "+919000000042") -> dict[str, Any]:
    return {"from": sender, "body": "Velachery la thanni, help venum", "message_id": message_id}


async def test_form_submission_is_stored_and_enqueued_with_its_trace_id(
    app: FastAPI, client: httpx.AsyncClient, db: AsyncSession
) -> None:
    response = await client.post(
        "/api/v1/intake/form", json=FORM, headers={"X-Trace-Id": "trace-abc-123"}
    )
    assert response.status_code == 202
    body = response.json()
    assert re.fullmatch(r"RG-[0-9A-HJKMNP-TV-Z]{8}", body["tracking_code"])
    assert body["status_url"] == f"/api/v1/intake/{body['tracking_id']}/status"

    stored = await db.get(RawMessage, uuid.UUID(body["tracking_id"]))
    assert stored is not None
    assert stored.channel is IntakeChannel.WEB_FORM
    assert stored.processing_status is ProcessingStatus.PENDING
    assert stored.sender_phone == "+919000000042"
    assert stored.trace_id == "trace-abc-123"
    assert stored.form_payload is not None
    assert stored.form_payload["people_count"] == 2

    [queued] = await app.state.resources.queue.receive(wait_seconds=2)
    assert queued.message_id == stored.id
    assert queued.trace_id == "trace-abc-123"


async def test_form_retry_with_same_idempotency_key_returns_the_original(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    headers = {"Idempotency-Key": "retry-key-0001"}
    first = await client.post("/api/v1/intake/form", json=FORM, headers=headers)
    second = await client.post("/api/v1/intake/form", json=FORM, headers=headers)
    assert (first.status_code, second.status_code) == (202, 200)
    assert first.json() == second.json()
    assert await _count(db) == 1


@pytest.mark.parametrize(
    "changes",
    [
        {"phone": "call me"},
        {"description": "   "},
        {"lat": 12.9},
        {"people_count": 0},
        {"need_types": ["helicopter"]},
        {"status": "resolved"},
    ],
)
async def test_form_invalid_input_is_refused_and_nothing_stored(
    client: httpx.AsyncClient, db: AsyncSession, changes: dict[str, Any]
) -> None:
    response = await client.post("/api/v1/intake/form", json=FORM | changes)
    assert response.status_code == 422
    assert await _count(db) == 0


async def test_form_queue_unreachable_still_accepts_and_stores(
    settings: Settings, db: AsyncSession
) -> None:
    app = create_app(settings.model_copy(update={"queue_endpoint_url": "http://127.0.0.1:1"}))
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        response = await http.post("/api/v1/intake/form", json=FORM)
    await app.state.resources.close()

    assert response.status_code == 202
    assert await _count(db) == 1


async def test_a_dead_queue_is_tried_a_few_times_then_skipped_and_every_report_is_kept(
    settings: Settings, db: AsyncSession
) -> None:
    app = create_app(settings.model_copy(update={"queue_endpoint_url": "http://127.0.0.1:1"}))
    transport = httpx.ASGITransport(app=app)
    skipped = ENQUEUE_SKIPPED._value.get()
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        for number in range(8):
            response = await http.post(
                "/api/v1/intake/form",
                json=FORM,
                headers={"Idempotency-Key": f"dead-queue-{number}"},
            )
            assert response.status_code == 202
    breaker = app.state.resources.queue.enqueue_breaker
    await app.state.resources.close()

    assert breaker.is_open
    # Three attempts opened it, so the other five never waited for the queue.
    assert ENQUEUE_SKIPPED._value.get() - skipped == 5
    assert await _count(db) == 8
    # Nothing is marked as enqueued that was not: the sweeper will find all eight.
    pending = await db.scalar(
        select(func.count())
        .select_from(RawMessage)
        .where(RawMessage.processing_status == ProcessingStatus.PENDING)
    )
    assert pending == 8


@pytest.mark.parametrize("channel", ["sms", "whatsapp"])
async def test_webhook_signed_message_is_accepted_with_a_reply(
    client: httpx.AsyncClient, db: AsyncSession, settings: Settings, channel: str
) -> None:
    response = await client.post(f"/api/v1/intake/webhook/{channel}", **_signed(_sms(), settings))
    assert response.status_code == 202
    assert response.json()["tracking_code"] in response.json()["reply"]
    stored = await db.scalar(select(RawMessage))
    assert stored is not None
    assert stored.channel.value == channel


async def test_webhook_redelivered_message_id_is_stored_once(
    client: httpx.AsyncClient, db: AsyncSession, settings: Settings
) -> None:
    request = _signed(_sms(), settings)
    first = await client.post("/api/v1/intake/webhook/sms", **request)
    second = await client.post("/api/v1/intake/webhook/sms", **request)
    assert (first.status_code, second.status_code) == (202, 200)
    assert first.json()["tracking_id"] == second.json()["tracking_id"]
    assert await _count(db) == 1


async def test_webhook_bad_or_missing_signature_is_refused(
    client: httpx.AsyncClient, db: AsyncSession, settings: Settings
) -> None:
    good = _signed(_sms(), settings)
    tampered = good | {"content": good["content"].replace(b"Velachery", b"Tambaram!")}
    unsigned = {"content": good["content"]}
    wrong_secret = _signed(
        _sms(), settings.model_copy(update={"webhook_secret": settings.jwt_secret})
    )
    for request in (tampered, unsigned, wrong_secret):
        response = await client.post("/api/v1/intake/webhook/sms", **request)
        assert response.status_code == 401
        assert response.json()["type"] == "invalid-signature"
    assert await _count(db) == 0


async def test_webhook_signed_but_malformed_body_is_a_validation_error(
    client: httpx.AsyncClient, settings: Settings
) -> None:
    response = await client.post(
        "/api/v1/intake/webhook/sms", **_signed({"body": "no sender"}, settings)
    )
    assert response.status_code == 422


async def test_form_rate_limit_returns_429_with_retry_after(
    client: httpx.AsyncClient, settings: Settings
) -> None:
    codes = []
    for _ in range(settings.rate_limit_form_per_minute + 1):
        response = await client.post("/api/v1/intake/form", json=FORM)
        codes.append(response.status_code)
    # A window boundary can fall inside the loop, so only the common case is exact.
    if codes[-1] != 429:
        response = await client.post("/api/v1/intake/form", json=FORM)
        for _ in range(settings.rate_limit_form_per_minute):
            response = await client.post("/api/v1/intake/form", json=FORM)
    assert response.status_code == 429
    assert response.json()["type"] == "rate-limited"
    assert 1 <= int(response.headers["Retry-After"]) <= 61


async def test_webhook_rate_limit_is_per_sender(settings: Settings, db: AsyncSession) -> None:
    strict = settings.model_copy(update={"rate_limit_webhook_per_minute": 2})
    app = create_app(strict)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        url = "/api/v1/intake/webhook/sms"
        noisy = [await http.post(url, **_signed(_sms(f"a-{n}"), strict)) for n in range(6)]
        other = await http.post(url, **_signed(_sms("b-1", "+919000000099"), strict))
    await app.state.resources.close()
    assert 429 in [r.status_code for r in noisy]
    assert other.status_code == 202


async def test_form_rate_limit_fails_open_when_redis_is_down(
    settings: Settings, db: AsyncSession
) -> None:
    app = create_app(
        settings.model_copy(
            update={"redis_url": "redis://127.0.0.1:1/0", "rate_limit_form_per_minute": 1}
        )
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        first = await http.post("/api/v1/intake/form", json=FORM)
        second = await http.post("/api/v1/intake/form", json=FORM)
    await app.state.resources.close()
    assert (first.status_code, second.status_code) == (202, 202)


async def test_status_reveals_progress_but_no_personal_data(client: httpx.AsyncClient) -> None:
    accepted = (await client.post("/api/v1/intake/form", json=FORM | {"name": "Priya"})).json()
    response = await client.get(accepted["status_url"])
    assert response.status_code == 200
    assert set(response.json()) == {"tracking_code", "status", "received_at", "updated_at"}
    assert response.json()["status"] == "received"
    for secret in ("9000000042", "Priya", "Velachery", "chest"):
        assert secret not in response.text


async def test_status_of_a_merged_duplicate_follows_the_primary_request(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    cluster = await factories.make_cluster(db)
    await factories.make_request(db, status=RequestStatus.EN_ROUTE, cluster_id=cluster.id)
    duplicate = await factories.make_request(
        db, status=RequestStatus.MERGED, cluster_id=cluster.id, is_primary=False
    )
    await db.commit()

    response = await client.get(f"/api/v1/intake/{duplicate.raw_message_id}/status")
    assert response.json()["status"] == "en_route"


async def test_status_of_unknown_tracking_id_is_not_found(client: httpx.AsyncClient) -> None:
    response = await client.get(f"/api/v1/intake/{uuid.uuid4()}/status")
    assert response.status_code == 404
