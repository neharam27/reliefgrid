"""Messages the worker gave up on: read them, fix the cause, send them round again."""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select, update

from app.audit import service as audit
from app.auth.rbac import require_roles
from app.db.models import IntakeChannel, ProcessingStatus, RawMessage, User, UserRole
from app.dependencies import ResourcesDep, SessionDep
from app.errors import InvalidTransitionError, NotFoundError
from app.intake.service import enqueue

Staff = Annotated[User, Depends(require_roles(UserRole.ADMIN, UserRole.COORDINATOR))]

router = APIRouter(prefix="/admin/failed-messages", tags=["admin"])


class FailedMessage(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tracking_code: str
    channel: IntakeChannel
    sender_phone: str | None
    body: str
    received_at: datetime
    attempts: int
    last_error: str | None


class Requeued(BaseModel):
    id: uuid.UUID
    processing_status: ProcessingStatus


@router.get("", summary="Messages that could not be processed")
async def list_failed(
    user: Staff, session: SessionDep, limit: Annotated[int, Query(ge=1, le=200)] = 100
) -> list[FailedMessage]:
    found = await session.scalars(
        select(RawMessage)
        .where(RawMessage.processing_status == ProcessingStatus.FAILED)
        .order_by(RawMessage.received_at)
        .limit(limit)
    )
    return [FailedMessage.model_validate(message) for message in found]


@router.post("/{message_id}/retry", status_code=202, summary="Process a failed message again")
async def retry(
    message_id: uuid.UUID,
    user: Staff,
    request: Request,
    session: SessionDep,
    resources: ResourcesDep,
) -> Requeued:
    reset = (
        await session.execute(
            update(RawMessage)
            .where(
                RawMessage.id == message_id,
                RawMessage.processing_status == ProcessingStatus.FAILED,
            )
            .values(
                processing_status=ProcessingStatus.PENDING,
                attempts=0,
                last_error=None,
                processing_started_at=None,
                requeued_at=None,
            )
            .returning(RawMessage.trace_id)
        )
    ).one_or_none()
    if reset is None:
        if await session.get(RawMessage, message_id) is None:
            raise NotFoundError("No such message.")
        raise InvalidTransitionError("Only a failed message can be retried.")

    trace_id = reset.trace_id or request.state.trace_id
    audit.record(
        session,
        entity_type="raw_message",
        entity_id=message_id,
        action="retried",
        actor_id=user.id,
        before={"processing_status": ProcessingStatus.FAILED},
        after={"processing_status": ProcessingStatus.PENDING},
        trace_id=trace_id,
    )
    await session.commit()
    # If this enqueue is lost the sweeper sends it: it is already older than the age limit.
    await enqueue(resources.queue, message_id, trace_id)
    return Requeued(id=message_id, processing_status=ProcessingStatus.PENDING)
