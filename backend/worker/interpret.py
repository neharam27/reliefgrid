"""Turns a raw message into the fields of a help request, using the AI pipeline."""

from collections.abc import Awaitable, Callable
from typing import Any

from ai.pipeline import Analysis
from ai.providers.base import FormFields
from app.db.models import IntakeChannel, RawMessage
from app.intake.schemas import FormSubmission
from app.resources import Resources

StepHook = Callable[[str, dict[str, Any]], Awaitable[None]]


async def _ignore(step: str, detail: dict[str, Any]) -> None:
    return None


async def interpret(
    resources: Resources, message: RawMessage, on_step: StepHook = _ignore
) -> Analysis:
    """Raises if the stored message cannot be understood or the provider fails; the worker retries.

    Form fields win over anything read from the text, and a pin on the map wins over any place name.
    """
    analyser = resources.analyser
    if message.channel is IntakeChannel.WEB_FORM:
        form = FormSubmission.model_validate(message.form_payload)
        pin = (form.lat, form.lng) if form.lat is not None and form.lng is not None else None
        return await analyser.analyse(
            form.description,
            FormFields(
                description=form.description,
                location_text=form.location_text,
                need_types=tuple(form.need_types),
                people_count=form.people_count,
                vulnerable=tuple(form.vulnerable),
                water_level=form.water_level,
                phone=form.phone,
            ),
            pin=pin,
            fallback_phone=form.phone,
            on_step=on_step,
        )
    return await analyser.analyse(
        message.body or "", None, fallback_phone=message.sender_phone, on_step=on_step
    )
