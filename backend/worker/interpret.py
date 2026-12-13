"""Turns a raw message into help-request fields, without AI.

Phase 4 replaces this with extraction, geocoding, deduplication and urgency rules. Until
then nothing has been assessed, so everything goes to a coordinator.
"""

from typing import Any

from ai.geocoding.gazetteer import find_place, nearest_area
from app.db.geo import make_point
from app.db.models import IntakeChannel, RawMessage, RequestStatus, UrgencyLevel
from app.intake.schemas import FormSubmission

# A name found in typed text locates a neighbourhood, not a house.
TYPED_PLACE_CONFIDENCE = 0.7
NOT_ASSESSED = "Not yet assessed: waiting for review"


def _form_fields(form: FormSubmission) -> dict[str, Any]:
    point: tuple[float, float] | None = None
    confidence: float | None = None
    area: str | None = None

    if form.lat is not None and form.lng is not None:
        point, confidence = (form.lat, form.lng), 1.0
        area = nearest_area(*point)
    elif form.location_text and (place := find_place(form.location_text)):
        point, confidence = (place.lat, place.lng), TYPED_PLACE_CONFIDENCE
        area = place.name if place.type == "neighbourhood" else nearest_area(*point)

    return {
        "description": form.description,
        "contact_phone": form.phone,
        "location": make_point(*point) if point else None,
        "location_text": form.location_text,
        "area": area,
        "geocode_confidence": confidence,
        "need_types": list(form.need_types),
        "people_count": form.people_count,
        "vulnerable": list(form.vulnerable),
        "water_level": form.water_level,
    }


def interpret(message: RawMessage) -> dict[str, Any]:
    """Raises if the stored message cannot be understood; the worker then retries."""
    if message.channel is IntakeChannel.WEB_FORM:
        fields = _form_fields(FormSubmission.model_validate(message.form_payload))
    else:
        fields = {"description": message.body, "contact_phone": message.sender_phone}

    reasons = ["low_ai_confidence"]
    if fields.get("location") is None:
        reasons.append("no_location")

    return fields | {
        "status": RequestStatus.NEEDS_REVIEW,
        "urgency": UrgencyLevel.MEDIUM,
        "urgency_reasons": [NOT_ASSESSED],
        "review_reasons": reasons,
    }
