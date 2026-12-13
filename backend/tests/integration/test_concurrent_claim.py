"""One task, a hundred volunteers, the same instant: exactly one may win.

Each claim runs on its own database connection, or the test would prove nothing.
"""

import asyncio
import time
from collections import Counter
from collections.abc import AsyncIterator

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import event, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.jwt import create_access_token
from app.config import Settings
from app.db.models import AuditEvent, HelpRequest, RequestStatus
from app.main import create_app
from tests import factories

CLAIMERS = 100
ROUNDS = 20


class ConnectionGauge:
    """Counts connections checked out of the pool at the same moment."""

    def __init__(self) -> None:
        self.current = self.peak = 0

    def checkout(self, *_: object) -> None:
        self.current += 1
        self.peak = max(self.peak, self.current)

    def checkin(self, *_: object) -> None:
        self.current -= 1


@pytest.fixture(scope="module")
async def crowd(settings: Settings) -> AsyncIterator[tuple[FastAPI, ConnectionGauge]]:
    """An app with a connection per claimer, already open so they start together."""
    app = create_app(
        settings.model_copy(update={"db_pool_size": CLAIMERS + 10, "db_max_overflow": 0})
    )
    engine = app.state.resources.engine
    connections = [await engine.connect() for _ in range(CLAIMERS)]
    for connection in connections:
        await connection.execute(text("SELECT 1"))
    for connection in connections:
        await connection.close()

    gauge = ConnectionGauge()
    event.listen(engine.sync_engine, "checkout", gauge.checkout)
    event.listen(engine.sync_engine, "checkin", gauge.checkin)
    yield app, gauge
    await app.state.resources.close()


@pytest.mark.slow
@pytest.mark.parametrize("round_number", range(ROUNDS))
async def test_concurrent_claim_exactly_one_of_a_hundred_wins(
    crowd: tuple[FastAPI, ConnectionGauge],
    db: AsyncSession,
    settings: Settings,
    round_number: int,
) -> None:
    app, gauge = crowd
    volunteers = [await factories.make_volunteer(db) for _ in range(CLAIMERS)]
    request = await factories.make_request(db)
    await db.commit()
    url = f"/api/v1/requests/{request.id}/claim"
    gauge.peak = 0

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test", timeout=30
    ) as http:
        headers = [
            {"Authorization": f"Bearer {create_access_token(v.id, settings)}"} for v in volunteers
        ]
        begun = time.perf_counter()
        responses = await asyncio.gather(*(http.post(url, headers=h) for h in headers))
        elapsed = time.perf_counter() - begun

    codes = Counter(response.status_code for response in responses)
    print(
        f"\nround={round_number + 1} ok={codes[200]} conflict={codes[409]} "
        f"peak_connections={gauge.peak} seconds={elapsed:.2f}"
    )
    assert codes == {200: 1, 409: CLAIMERS - 1}
    [winner] = [r.json()["claimed_by"] for r in responses if r.status_code == 200]
    assert {r.json()["type"] for r in responses if r.status_code == 409} == {"claim-conflict"}

    stored = await db.get_one(HelpRequest, request.id, populate_existing=True)
    assert (str(stored.claimed_by), stored.status) == (winner, RequestStatus.CLAIMED)
    assert stored.version == 2
    claims = list(await db.scalars(select(AuditEvent).where(AuditEvent.action == "claimed")))
    assert [str(claim.actor_id) for claim in claims] == [winner]
    # Proof of real contention: most claimers held a connection at once.
    assert gauge.peak >= CLAIMERS // 2
