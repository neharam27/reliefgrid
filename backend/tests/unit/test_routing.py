import pytest

from ai.routing import route
from app.db.models import RequestStatus as S
from app.db.models import UrgencyLevel as U

OK = {
    "urgency": U.MEDIUM,
    "ai_confidence": 0.9,
    "geocode_confidence": 0.8,
    "has_location": True,
    "has_needs": True,
    "possible_duplicate": False,
    "possible_spam": False,
}


def test_a_clear_request_goes_straight_to_volunteers() -> None:
    result = route(**OK)  # type: ignore[arg-type]
    assert result.status is S.OPEN
    assert result.review_reasons == []


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"urgency": U.CRITICAL}, "critical"),
        ({"ai_confidence": 0.69}, "low_ai_confidence"),
        ({"has_needs": False}, "low_ai_confidence"),
        ({"geocode_confidence": 0.59}, "low_geocode_confidence"),
        ({"has_location": False, "geocode_confidence": None}, "no_location"),
        ({"possible_duplicate": True}, "possible_duplicate"),
        ({"possible_spam": True}, "possible_spam"),
    ],
)
def test_each_reason_sends_it_to_review(change: dict[str, object], reason: str) -> None:
    result = route(**{**OK, **change})  # type: ignore[arg-type]
    assert result.status is S.NEEDS_REVIEW
    assert reason in result.review_reasons


def test_thresholds_are_inclusive_of_the_boundary() -> None:
    assert route(**{**OK, "ai_confidence": 0.7, "geocode_confidence": 0.6}).status is S.OPEN  # type: ignore[arg-type]


def test_all_reasons_are_kept() -> None:
    result = route(
        **{**OK, "urgency": U.CRITICAL, "possible_duplicate": True, "ai_confidence": 0.1}  # type: ignore[arg-type]
    )
    assert result.review_reasons == ["critical", "low_ai_confidence", "possible_duplicate"]
