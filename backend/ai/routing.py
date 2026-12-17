"""Whether a new request can go straight to volunteers or needs a person first."""

from dataclasses import dataclass

from app.db.models import RequestStatus, UrgencyLevel

AI_CONFIDENCE_MIN = 0.7
GEOCODE_CONFIDENCE_MIN = 0.6


@dataclass(frozen=True)
class Routing:
    status: RequestStatus
    review_reasons: list[str]


def route(
    *,
    urgency: UrgencyLevel,
    ai_confidence: float,
    geocode_confidence: float | None,
    has_location: bool,
    has_needs: bool,
    possible_duplicate: bool,
    possible_spam: bool,
    outside_area: bool = False,
) -> Routing:
    """Every reason is kept, so a coordinator sees why a request is waiting for them."""
    reasons: list[str] = []
    if urgency is UrgencyLevel.CRITICAL:
        reasons.append("critical")
    if ai_confidence < AI_CONFIDENCE_MIN or not has_needs:
        reasons.append("low_ai_confidence")
    if not has_location:
        reasons.append("no_location")
    elif geocode_confidence is not None and geocode_confidence < GEOCODE_CONFIDENCE_MIN:
        reasons.append("low_geocode_confidence")
    if outside_area:
        reasons.append("outside_service_area")
    if possible_duplicate:
        reasons.append("possible_duplicate")
    if possible_spam:
        reasons.append("possible_spam")
    status = RequestStatus.NEEDS_REVIEW if reasons else RequestStatus.OPEN
    return Routing(status, reasons)
