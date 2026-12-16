import json

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.jwt import create_access_token
from app.config import Settings
from app.db.models import HelpRequest, IntakeChannel, RawMessage, UserRole
from app.realtime.pubsub import CHANNEL
from app.resources import Resources
from tests import factories
from worker.main import Worker

BODY = {"sender": "+91 90000 00077", "body": "Velachery la thanni, 3 per, paati irukkanga"}


@pytest.fixture
async def headers(db: AsyncSession, settings: Settings) -> dict[str, str]:
    coordinator = await factories.make_user(db, UserRole.COORDINATOR)
    await db.commit()
    return {"Authorization": f"Bearer {create_access_token(coordinator.id, settings)}"}


async def test_a_simulated_message_runs_the_real_pipeline_and_reports_each_step(
    client: httpx.AsyncClient, db: AsyncSession, headers: dict[str, str], app_resources: Resources
) -> None:
    pubsub = app_resources.redis.pubsub()
    await pubsub.subscribe(CHANNEL)

    response = await client.post("/api/v1/demo/messages", json=BODY, headers=headers)

    assert response.status_code == 202, response.text
    accepted = response.json()
    stored = await db.scalar(select(RawMessage))
    assert stored is not None
    assert (stored.channel, stored.sender_phone) == (IntakeChannel.SMS, "+91 90000 00077")
    assert stored.trace_id == accepted["trace_id"]

    await Worker(app_resources).run_once()

    steps: list[str] = []
    for _ in range(40):
        message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=0.3)
        if message:
            event = json.loads(message["data"])
            if event["type"] == "pipeline.step":
                assert event["trace_id"] == accepted["trace_id"]
                steps.append(event["data"]["step"])
        if "routed" in steps:
            break
    await pubsub.aclose()
    assert steps == ["received", "extracted", "geocoded", "scored", "deduped", "routed"]
    request = await db.scalar(select(HelpRequest).execution_options(populate_existing=True))
    assert request is not None and request.area == "Velachery"


async def test_it_is_not_there_outside_demo_mode(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    app_resources: Resources,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The app is shared by every test, so the change must be undone afterwards.
    monkeypatch.setattr(
        app_resources, "settings", app_resources.settings.model_copy(update={"demo_mode": False})
    )
    response = await client.post("/api/v1/demo/messages", json=BODY, headers=headers)
    assert response.status_code == 404


async def test_only_staff_may_use_it(
    client: httpx.AsyncClient, db: AsyncSession, settings: Settings
) -> None:
    assert (await client.post("/api/v1/demo/messages", json=BODY)).status_code == 401
    volunteer = await factories.make_volunteer(db)
    await db.commit()
    token = create_access_token(volunteer.id, settings)
    response = await client.post(
        "/api/v1/demo/messages", json=BODY, headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 403


async def test_an_empty_message_is_refused(
    client: httpx.AsyncClient, headers: dict[str, str]
) -> None:
    response = await client.post(
        "/api/v1/demo/messages", json={"sender": "+91 90000 00077", "body": ""}, headers=headers
    )
    assert response.status_code == 422
