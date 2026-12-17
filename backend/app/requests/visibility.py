"""What a given person is shown. A reporter's number goes only to whoever is helping them."""

import re

from app.db.models import HelpRequest, User
from app.requests.schemas import RequestOut
from app.requests.service import is_coordinator
from app.requests.state_machine import HELD

# Ten or more digits, allowing spaces and hyphens between them. PIN codes have six.
_PHONE_LIKE = re.compile(r"(?<!\d)\+?\d(?:[\s-]?\d){9,14}(?!\d)")
HIDDEN = "[number hidden]"
# How far around a volunteer they are told about open requests.
VOLUNTEER_RADIUS_M = 10_000


def redact_phones(text: str | None) -> str | None:
    return None if text is None else _PHONE_LIKE.sub(HIDDEN, text)


def holds(user: User, request: HelpRequest) -> bool:
    return request.claimed_by == user.id and request.status in HELD


def present(request: HelpRequest, user: User, *, distance_m: float | None = None) -> RequestOut:
    out = RequestOut.model_validate(request)
    out.distance_m = distance_m
    return out if is_coordinator(user) or holds(user, request) else redact(out)


def redact(out: RequestOut) -> RequestOut:
    """A copy without the reporter's number, including any typed into the free text."""
    return out.model_copy(
        update={
            "contact_phone": None,
            "description": redact_phones(out.description),
            "summary_en": redact_phones(out.summary_en),
            "location_text": redact_phones(out.location_text),
        }
    )
