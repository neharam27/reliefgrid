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


def _at_named_place(text: str) -> dict[str, Any]:
    """Location fields for the place named in the text, or nothing."""
    place = find_place(text)
    if place is None:
        return {}
    area = place.name if place.type == "neighbourhood" else nearest_area(place.lat, place.lng)
    return {
        "location": make_point(place.lat, place.lng),
        "area": area,
        "geocode_confidence": TYPED_PLACE_CONFIDENCE,
    }


def _form_fields(form: FormSubmission) -> dict[str, Any]:
    located: dict[str, Any] = {}
    if form.lat is not None and form.lng is not None:
        located = {
            "location": make_point(form.lat, form.lng),
            "area": nearest_area(form.lat, form.lng),
            "geocode_confidence": 1.0,
        }
    elif form.location_text:
        located = _at_named_place(form.location_text)

    return located | {
        "description": form.description,
        "contact_phone": form.phone,
        "location_text": form.location_text,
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
        fields |= _at_named_place(message.body)

    reasons = ["low_ai_confidence"]
    if fields.get("location") is None:
        reasons.append("no_location")

    return fields | {
        "status": RequestStatus.NEEDS_REVIEW,
        "urgency": UrgencyLevel.MEDIUM,
        "urgency_reasons": [NOT_ASSESSED],
        "review_reasons": reasons,
    }
