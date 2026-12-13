"""Every pair of statuses and every kind of actor, against the documented table."""

from itertools import product

import pytest

from app.db.models import RequestStatus as S
from app.errors import ForbiddenError, InvalidTransitionError
from app.requests.state_machine import TRANSITIONS, Actor, check

# Written out separately from the implementation: (from, to) -> who may.
FIELD = "claimant coordinator"
EXPECTED = {
    ("needs_review", "open"): "coordinator",
    ("needs_review", "rejected"): "coordinator",
    ("needs_review", "merged"): "coordinator system",
    ("open", "claimed"): FIELD,
    ("open", "rejected"): "coordinator",
    ("open", "merged"): "coordinator system",
    ("claimed", "en_route"): FIELD,
    ("claimed", "open"): FIELD,
    ("claimed", "unreachable"): FIELD,
    ("en_route", "on_site"): FIELD,
    ("en_route", "open"): FIELD,
    ("en_route", "unreachable"): FIELD,
    ("on_site", "resolved"): FIELD,
    ("on_site", "unreachable"): FIELD,
    ("unreachable", "open"): "coordinator",
}


@pytest.mark.parametrize(("source", "target", "actor"), list(product(S, S, Actor)))
def test_transition_is_allowed_exactly_as_documented(source: S, target: S, actor: Actor) -> None:
    allowed = EXPECTED.get((source.value, target.value))
    if allowed is None:
        with pytest.raises(InvalidTransitionError):
            check(source, target, actor)
    elif actor.value in allowed.split():
        check(source, target, actor)
    else:
        with pytest.raises(ForbiddenError):
            check(source, target, actor)


def test_finished_requests_never_move_again() -> None:
    assert not {source for source, _ in TRANSITIONS} & {S.RESOLVED, S.REJECTED, S.MERGED}
