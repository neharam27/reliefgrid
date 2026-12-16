import pytest

from ai.urgency_rules import score
from app.db.models import UrgencyLevel as U


@pytest.mark.parametrize(
    ("needs", "vulnerable", "people", "water", "level", "first_rule"),
    [
        (["medical"], ["elderly"], None, None, U.CRITICAL, "R1"),
        (["medical"], ["child", "pregnant"], 3, None, U.CRITICAL, "R1"),
        ([], [], None, "chest", U.CRITICAL, "R2"),
        (["food"], [], None, "above_head", U.CRITICAL, "R2"),
        (["rescue"], ["disabled"], None, None, U.CRITICAL, "R3"),
        (["rescue"], [], None, None, U.HIGH, "R4"),
        (["medical"], [], None, None, U.HIGH, "R5"),
        ([], [], None, "waist", U.HIGH, "R6"),
        (["food"], [], 10, None, U.HIGH, "R7"),
        (["food"], [], 250, None, U.HIGH, "R7"),
        (["water"], ["child"], 2, None, U.HIGH, "R8"),
        (["shelter"], ["elderly"], None, None, U.HIGH, "R8"),
        (["food"], [], 9, None, U.MEDIUM, "R9"),
        (["food", "water", "shelter"], [], None, None, U.MEDIUM, "R9"),
        ([], [], None, None, U.LOW, "R10"),
        ([], [], 3, "knee", U.LOW, "R10"),
        ([], ["elderly"], None, "ankle", U.LOW, "R10"),
        (["evacuation"], [], None, None, U.LOW, "R10"),
    ],
)
def test_each_rule(
    needs: list[str],
    vulnerable: list[str],
    people: int | None,
    water: str | None,
    level: U,
    first_rule: str,
) -> None:
    got, reasons = score(needs, vulnerable, people, water)
    assert got is level
    assert reasons[0].startswith(first_rule + ":")


def test_every_matching_rule_is_recorded_and_the_highest_wins() -> None:
    level, reasons = score(["rescue", "medical", "food"], ["elderly"], 12, "chest")
    assert level is U.CRITICAL
    ids = [r.split(":")[0] for r in reasons]
    assert ids == ["R1", "R2", "R3", "R4", "R5", "R7", "R8"]


def test_reasons_name_who_is_vulnerable() -> None:
    _, reasons = score(["rescue"], ["child", "elderly"], None, None)
    assert reasons[0] == "R3: rescue need + child and elderly present"


def test_evacuation_alone_is_not_urgent() -> None:
    assert score(["evacuation"], [], None, None)[0] is U.LOW


def test_the_message_has_no_way_to_change_the_level() -> None:
    # The scorer takes only extracted facts, so wording inside a message cannot reach it.
    assert score(["water"], [], None, None)[0] is U.MEDIUM
