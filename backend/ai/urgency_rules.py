"""How urgent a request is, from fixed rules.

The language model reads the message; it never decides urgency. That keeps the decision
explainable, testable, and out of reach of anything a message says. Every rule that applies
is recorded, and the highest level wins.
"""

from collections.abc import Collection
from dataclasses import dataclass

from app.db.models import UrgencyLevel

LARGE_GROUP = 10
BASIC = {"food", "water", "shelter"}
_ORDER = {
    UrgencyLevel.LOW: 0,
    UrgencyLevel.MEDIUM: 1,
    UrgencyLevel.HIGH: 2,
    UrgencyLevel.CRITICAL: 3,
}


@dataclass(frozen=True)
class Rule:
    id: str
    level: UrgencyLevel


def _who(vulnerable: Collection[str]) -> str:
    return " and ".join(sorted(vulnerable))


def score(
    need_types: Collection[str],
    vulnerable: Collection[str],
    people_count: int | None,
    water_level: str | None,
) -> tuple[UrgencyLevel, list[str]]:
    """The urgency level and a human-readable reason for every rule that matched."""
    needs = set(need_types)
    hits: list[tuple[UrgencyLevel, str]] = []
    has_vulnerable = bool(vulnerable)

    if "medical" in needs and has_vulnerable:
        hits.append((UrgencyLevel.CRITICAL, f"R1: medical need + {_who(vulnerable)} present"))
    if water_level in ("chest", "above_head"):
        hits.append((UrgencyLevel.CRITICAL, "R2: water at chest level or above"))
    if "rescue" in needs and has_vulnerable:
        hits.append((UrgencyLevel.CRITICAL, f"R3: rescue need + {_who(vulnerable)} present"))
    if "rescue" in needs:
        hits.append((UrgencyLevel.HIGH, "R4: rescue needed"))
    if "medical" in needs:
        hits.append((UrgencyLevel.HIGH, "R5: medical need"))
    if water_level == "waist":
        hits.append((UrgencyLevel.HIGH, "R6: water at waist level"))
    if people_count is not None and people_count >= LARGE_GROUP:
        hits.append((UrgencyLevel.HIGH, f"R7: large group ({people_count} people)"))
    if needs & BASIC and has_vulnerable:
        hits.append((UrgencyLevel.HIGH, f"R8: basic needs + {_who(vulnerable)} present"))
    if needs and needs <= BASIC:
        hits.append((UrgencyLevel.MEDIUM, "R9: basic needs only"))

    if not hits:
        return UrgencyLevel.LOW, ["R10: no urgent signals"]
    level = max((level for level, _ in hits), key=_ORDER.__getitem__)
    return level, [reason for _, reason in hits]
