"""Who changed what, and when. Stored as before/after of only the fields that changed."""

import uuid
from collections.abc import Mapping
from typing import Any

from fastapi.encoders import jsonable_encoder
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AuditEvent, User


def changed_fields(
    before: Mapping[str, Any], after: Mapping[str, Any]
) -> tuple[dict[str, Any], dict[str, Any]]:
    keys = [key for key in after if before.get(key) != after[key]]
    return {key: before.get(key) for key in keys}, {key: after[key] for key in keys}


def record(
    session: AsyncSession,
    *,
    entity_id: uuid.UUID,
    action: str,
    entity_type: str = "help_request",
    actor_id: uuid.UUID | None = None,  # None means the system
    before: Mapping[str, Any] | None = None,
    after: Mapping[str, Any] | None = None,
    note: str | None = None,
    trace_id: str | None = None,
) -> None:
    """Adds an event to the session. It commits together with the change it describes."""
    old, new = changed_fields(before or {}, after or {})
    if note:
        new["note"] = note
    session.add(
        AuditEvent(
            actor_id=actor_id,
            entity_type=entity_type,
            entity_id=entity_id,
            action=action,
            before=jsonable_encoder(old) or None,
            after=jsonable_encoder(new) or None,
            trace_id=trace_id,
        )
    )


async def history(
    session: AsyncSession, entity_id: uuid.UUID, entity_type: str = "help_request"
) -> list[tuple[AuditEvent, str | None]]:
    """Events oldest first, each with the actor's name."""
    rows = await session.execute(
        select(AuditEvent, User.name)
        .outerjoin(User, User.id == AuditEvent.actor_id)
        .where(AuditEvent.entity_type == entity_type, AuditEvent.entity_id == entity_id)
        .order_by(AuditEvent.created_at, AuditEvent.id)
    )
    return [(event, name) for event, name in rows]
