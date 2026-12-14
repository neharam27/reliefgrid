"""Public intake. Everything here is reachable without a login."""

import json
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request, Response
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError

from app.db.models import IntakeChannel, RawMessage
from app.dependencies import ResourcesDep, SessionDep
from app.errors import InvalidSignatureError
from app.intake import service, signing
from app.intake.schemas import (
    FormSubmission,
    IntakeAccepted,
    IntakeStatus,
    WebhookAccepted,
    WebhookMessage,
)
from app.ratelimit import enforce, limit_form_by_ip

router = APIRouter(prefix="/intake", tags=["intake"])

IdempotencyKey = Annotated[
    str | None,
    Header(
        alias="Idempotency-Key",
        min_length=8,
        max_length=200,
        description="Send the same random value when retrying, to avoid a second report",
    ),
]


def _accepted(message: RawMessage) -> IntakeAccepted:
    return IntakeAccepted(
        tracking_id=message.id,
        tracking_code=message.tracking_code,
        status_url=f"/api/v1/intake/{message.id}/status",
    )


@router.post(
    "/form",
    status_code=202,
    summary="Report a need through the web form",
    dependencies=[Depends(limit_form_by_ip)],
    responses={200: {"description": "This Idempotency-Key was already accepted"}},
)
async def submit_form(
    body: FormSubmission,
    request: Request,
    response: Response,
    session: SessionDep,
    resources: ResourcesDep,
    idempotency_key: IdempotencyKey = None,
) -> IntakeAccepted:
    message, created = await service.accept(
        session,
        resources.queue,
        channel=IntakeChannel.WEB_FORM,
        body=body.description,
        sender_phone=body.phone,
        form_payload=body.model_dump(mode="json"),
        idempotency_key=idempotency_key,
        trace_id=request.state.trace_id,
    )
    if not created:
        response.status_code = 200
    return _accepted(message)


def _parse(raw: bytes) -> WebhookMessage:
    # Parsed here rather than by pydantic, which would refuse a half emoji before it could
    # be cleaned.
    try:
        return WebhookMessage.model_validate(json.loads(raw))
    except ValidationError as error:
        raise RequestValidationError(error.errors()) from error
    except (ValueError, RecursionError) as error:
        raise RequestValidationError(
            [{"loc": ("body",), "msg": "Invalid JSON", "type": "json_invalid"}]
        ) from error


async def _webhook(
    channel: IntakeChannel,
    request: Request,
    response: Response,
    session: SessionDep,
    resources: ResourcesDep,
) -> WebhookAccepted:
    raw = await request.body()
    secret = resources.settings.webhook_secret.get_secret_value()
    if not signing.verify(raw, request.headers.get(signing.SIGNATURE_HEADER), secret):
        raise InvalidSignatureError("The webhook signature is missing or wrong.")
    data = _parse(raw)

    # Limited only after the signature check, so strangers cannot use up a sender's quota.
    await enforce(
        resources.redis,
        f"webhook:{data.sender}",
        resources.settings.rate_limit_webhook_per_minute,
    )
    message, created = await service.accept(
        session,
        resources.queue,
        channel=channel,
        body=data.body,
        sender_phone=data.sender,
        form_payload=None,
        idempotency_key=data.message_id,
        trace_id=request.state.trace_id,
    )
    if not created:
        response.status_code = 200
    accepted = _accepted(message)
    reply = (
        f"ReliefGrid: we received your message. Your code is {message.tracking_code}. "
        f"உங்கள் செய்தி கிடைத்தது."
    )
    return WebhookAccepted(**accepted.model_dump(), reply=reply)


_SIGNED_BODY = {
    "requestBody": {
        "required": True,
        "content": {"application/json": {"schema": WebhookMessage.model_json_schema()}},
    }
}


@router.post(
    "/webhook/sms", status_code=202, summary="Signed SMS webhook", openapi_extra=_SIGNED_BODY
)
async def sms_webhook(
    request: Request, response: Response, session: SessionDep, resources: ResourcesDep
) -> WebhookAccepted:
    return await _webhook(IntakeChannel.SMS, request, response, session, resources)


@router.post(
    "/webhook/whatsapp",
    status_code=202,
    summary="Signed WhatsApp webhook",
    openapi_extra=_SIGNED_BODY,
)
async def whatsapp_webhook(
    request: Request, response: Response, session: SessionDep, resources: ResourcesDep
) -> WebhookAccepted:
    return await _webhook(IntakeChannel.WHATSAPP, request, response, session, resources)


@router.get("/{tracking_id}/status", summary="Check on a report")
async def status(tracking_id: uuid.UUID, session: SessionDep) -> IntakeStatus:
    return await service.public_status(session, tracking_id)
