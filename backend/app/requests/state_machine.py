"""Which status may follow which, and who may make the move. No database access."""

from enum import StrEnum

from app.db.models import RequestStatus
from app.errors import ForbiddenError, InvalidTransitionError

S = RequestStatus


class Actor(StrEnum):
    CLAIMANT = "claimant"  # a volunteer, acting on a request they hold or are taking
    COORDINATOR = "coordinator"  # admins too
    SYSTEM = "system"


_COORDINATOR = frozenset({Actor.COORDINATOR})
_FIELD = frozenset({Actor.CLAIMANT, Actor.COORDINATOR})
_MERGE = frozenset({Actor.COORDINATOR, Actor.SYSTEM})

TRANSITIONS: dict[tuple[RequestStatus, RequestStatus], frozenset[Actor]] = {
    (S.NEEDS_REVIEW, S.OPEN): _COORDINATOR,
    (S.NEEDS_REVIEW, S.REJECTED): _COORDINATOR,
    (S.NEEDS_REVIEW, S.MERGED): _MERGE,
    (S.OPEN, S.CLAIMED): _FIELD,
    (S.OPEN, S.REJECTED): _COORDINATOR,
    (S.OPEN, S.MERGED): _MERGE,
    (S.CLAIMED, S.EN_ROUTE): _FIELD,
    (S.CLAIMED, S.OPEN): _FIELD,
    (S.CLAIMED, S.UNREACHABLE): _FIELD,
    (S.EN_ROUTE, S.ON_SITE): _FIELD,
    (S.EN_ROUTE, S.OPEN): _FIELD,
    (S.EN_ROUTE, S.UNREACHABLE): _FIELD,
    (S.ON_SITE, S.RESOLVED): _FIELD,
    (S.ON_SITE, S.UNREACHABLE): _FIELD,
    (S.UNREACHABLE, S.OPEN): _COORDINATOR,
    (S.MERGED, S.NEEDS_REVIEW): _COORDINATOR,  # a merge that turned out to be a mistake
}

# A volunteer holds the request in these statuses.
HELD = frozenset({S.CLAIMED, S.EN_ROUTE, S.ON_SITE})


def check(source: RequestStatus, target: RequestStatus, actor: Actor) -> None:
    allowed = TRANSITIONS.get((source, target))
    if allowed is None:
        raise InvalidTransitionError(f"A {source} request cannot become {target}.")
    if actor not in allowed:
        raise ForbiddenError(f"A {actor} cannot make this change.")
