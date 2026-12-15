"""Publishes state changes on Redis, where the WebSocket fan-out (realtime/ws.py) hears them.

Always call this after the commit, so a subscriber that reads back sees the change.
A lost event only delays a screen update (clients refetch on reconnect), so publishing
never fails the operation that caused it.
"""

import asyncio
import uuid
from datetime import UTC, datetime
from typing import Any

import structlog
from pydantic import BaseModel, Field
from redis.asyncio import Redis

from app.db.models import HelpRequest, RequestStatus
from app.requests.schemas import RequestOut

CHANNEL = "rg:events"
_PUBLISH_TIMEOUT_SECONDS = 1.0
# Volunteers never receive requests that have not passed review.
_COORDINATOR_ONLY = {RequestStatus.NEEDS_REVIEW, RequestStatus.REJECTED, RequestStatus.MERGED}

log = structlog.get_logger(__name__)


class Event(BaseModel):
    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    type: str
    ts: datetime = Field(default_factory=lambda: datetime.now(UTC))
    trace_id: str | None
    audience: list[str]
    data: dict[str, Any]
    # People to tell even if they are far away. Never sent to clients.
    notify: list[uuid.UUID] = Field(default_factory=list)


def request_event(
    event_type: str,
    request: HelpRequest,
    previous: RequestStatus | None = None,
    holder: uuid.UUID | None = None,
) -> Event:
    """A snapshot. The fan-out must still strip contact details per recipient."""
    audience = ["coordinator"]
    # Volunteers also hear when something they could see is withdrawn, to drop it.
    was_visible = previous is not None and previous not in _COORDINATOR_ONLY
    if was_visible or request.status not in _COORDINATOR_ONLY:
        audience.append("volunteer")
    return Event(
        type=event_type,
        trace_id=request.trace_id,
        audience=audience,
        data=RequestOut.model_validate(request).model_dump(mode="json"),
        notify=[holder] if holder else [],
    )


async def publish(redis: Redis, event: Event) -> None:
    try:
        await asyncio.wait_for(
            redis.publish(CHANNEL, event.model_dump_json()), _PUBLISH_TIMEOUT_SECONDS
        )
    except Exception:
        log.warning("events.publish_failed", event_type=event.type, exc_info=True)
