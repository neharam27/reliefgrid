"""Tools for the live demo. Every route is a 404 unless DEMO_MODE is on."""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from app.auth.rbac import require_roles
from app.db.models import IntakeChannel, User, UserRole
from app.dependencies import ResourcesDep, SessionDep
from app.errors import NotFoundError
from app.intake import service
from app.intake.schemas import IntakeAccepted

Staff = Annotated[User, Depends(require_roles(UserRole.ADMIN, UserRole.COORDINATOR))]

router = APIRouter(prefix="/demo", tags=["demo"])


class SimulatedMessage(BaseModel):
    sender: str = Field(
        default="+91 90000 00099", max_length=25, description="A made-up number, never a real one"
    )
    body: str = Field(min_length=1, max_length=2000)
    channel: Literal["sms", "whatsapp"] = "sms"


class SimulatedAccepted(IntakeAccepted):
    trace_id: str = Field(description="Matches the trace_id of the pipeline.step events")


@router.post("/messages", status_code=202, summary="Send a message as if from a phone")
async def send_message(
    body: SimulatedMessage,
    request: Request,
    user: Staff,
    session: SessionDep,
    resources: ResourcesDep,
) -> SimulatedAccepted:
    """Goes through the same intake as a real gateway, minus the signature."""
    if not resources.settings.demo_mode:
        raise NotFoundError("Not found.")
    trace_id = f"sim-{uuid.uuid4().hex[:12]}"
    message, _ = await service.accept(
        session,
        resources.queue,
        channel=IntakeChannel(body.channel),
        body=body.body.strip(),
        sender_phone=body.sender,
        form_payload=None,
        idempotency_key=None,
        trace_id=trace_id,
    )
    return SimulatedAccepted(
        tracking_id=message.id,
        tracking_code=message.tracking_code,
        status_url=f"/api/v1/intake/{message.id}/status",
        trace_id=trace_id,
    )
