"""Scores a run against the labelled messages. Pure functions, no I/O."""

import math
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from app.config import Settings

LEVELS = ("low", "medium", "high", "critical")
LOCATION_TOLERANCE_M = 1500.0
DUPLICATE_RADIUS_M = 500.0
# Every message in the set names a neighbourhood and has no map pin, so the cut-off the pipeline
# applies to such reports is the one that counts here.
DEFAULT_THRESHOLD = float(Settings.model_fields["dedup_area_similarity"].default)


@dataclass
class Row:
    """One message: what it should say, and what the pipeline made of it."""

    id: str
    lang: str
    group: str | None
    gold: dict[str, Any]
    gold_point: tuple[float, float] | None
    need_types: list[str]
    vulnerable: list[str]
    people_count: int | None
    water_level: str | None
    is_spam: bool
    urgency: str
    confidence: float
    point: tuple[float, float] | None
    embedding: list[float] | None
    seconds: float
    error: str | None = None


@dataclass
class Prf:
    precision: float
    recall: float
    f1: float
    support: int

    def as_dict(self) -> dict[str, float]:
        return {k: round(v, 4) for k, v in vars(self).items()}


def prf(tp: int, fp: int, fn: int) -> Prf:
    precision = tp / (tp + fp) if tp + fp else 1.0
    recall = tp / (tp + fn) if tp + fn else 1.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return Prf(precision, recall, f1, tp + fn)


def set_prf(pairs: Sequence[tuple[set[str], set[str]]]) -> Prf:
    """Micro-averaged over every label of every message."""
    tp = sum(len(p & g) for p, g in pairs)
    fp = sum(len(p - g) for p, g in pairs)
    fn = sum(len(g - p) for p, g in pairs)
    return prf(tp, fp, fn)


def metres(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lng1, lat2, lng2 = map(math.radians, (*a, *b))
    h = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    )
    return 2 * 6_371_000 * math.asin(math.sqrt(h))


def located_correctly(row: Row) -> bool:
    if row.gold_point is None:
        return row.point is None
    return row.point is not None and metres(row.point, row.gold_point) <= LOCATION_TOLERANCE_M


@dataclass
class Duplicates:
    threshold: float
    prf: Prf
    gold_pairs: int


def duplicate_scores(
    rows: Sequence[Row], thresholds: Sequence[float] = (DEFAULT_THRESHOLD,)
) -> list[Duplicates]:
    """Pairwise: is each pair the pipeline would merge a pair that really is one incident?"""
    # The hand-written seeds are not labelled for duplicates: another seed may describe the
    # same street, so only the generated messages, whose incidents are unique, are scored.
    usable = [
        r
        for r in rows
        if r.embedding is not None and not r.gold["is_spam"] and not r.id.startswith("seed-")
    ]
    if len(usable) < 2:
        return [Duplicates(t, prf(0, 0, 0), 0) for t in thresholds]
    vectors = np.array([r.embedding for r in usable], dtype=float)
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    unit = vectors / np.where(norms == 0, 1, norms)
    similarity = unit @ unit.T
    near = np.zeros_like(similarity, dtype=bool)
    for i, a in enumerate(usable):
        for j in range(i + 1, len(usable)):
            b = usable[j]
            if a.point and b.point and metres(a.point, b.point) <= DUPLICATE_RADIUS_M:
                near[i, j] = True
    same = np.zeros_like(near)
    for i, a in enumerate(usable):
        if a.group is None:
            continue
        for j in range(i + 1, len(usable)):
            same[i, j] = usable[j].group == a.group
    upper = np.triu(np.ones_like(near), k=1)
    gold = int((same & upper.astype(bool)).sum())
    results = []
    for threshold in thresholds:
        merged = near & (similarity >= threshold) & upper.astype(bool)
        tp = int((merged & same).sum())
        results.append(
            Duplicates(
                threshold,
                prf(tp, int(merged.sum()) - tp, gold - tp),
                gold,
            )
        )
    return results


def urgency_confusion(rows: Sequence[Row]) -> list[list[int]]:
    grid = [[0] * len(LEVELS) for _ in LEVELS]
    for r in rows:
        grid[LEVELS.index(r.gold["urgency"])][LEVELS.index(r.urgency)] += 1
    return grid


@dataclass
class Calibration:
    edges: list[float] = field(default_factory=lambda: [0.0, 0.5, 0.7, 0.85, 1.0001])
    count: list[int] = field(default_factory=list)
    correct: list[float] = field(default_factory=list)


def calibration(rows: Sequence[Row]) -> Calibration:
    """Of the messages the pipeline was this sure about, how many had every need right."""
    out = Calibration()
    for low, high in zip(out.edges, out.edges[1:], strict=False):
        group = [r for r in rows if low <= r.confidence < high and not r.gold["is_spam"]]
        out.count.append(len(group))
        right = sum(set(r.need_types) == set(r.gold["need_types"]) for r in group)
        out.correct.append(round(right / len(group), 4) if group else 0.0)
    return out


def summarise(rows: Sequence[Row], thresholds: Sequence[float]) -> dict[str, Any]:
    helpful = [r for r in rows if not r.gold["is_spam"]]
    spam = prf(
        sum(r.is_spam and r.gold["is_spam"] for r in rows),
        sum(r.is_spam and not r.gold["is_spam"] for r in rows),
        sum(not r.is_spam and r.gold["is_spam"] for r in rows),
    )
    by_need: dict[str, dict[str, float]] = {}
    for need in sorted({n for r in helpful for n in r.gold["need_types"]}):
        by_need[need] = set_prf(
            [({need} & set(r.need_types), {need} & set(r.gold["need_types"])) for r in helpful]
        ).as_dict()

    order = {name: i for i, name in enumerate(LEVELS)}
    under = sum(order[r.urgency] < order[r.gold["urgency"]] for r in helpful)
    critical = [r for r in helpful if r.gold["urgency"] == "critical"]
    sweep = duplicate_scores(rows, thresholds)
    default = next((d for d in sweep if d.threshold == DEFAULT_THRESHOLD), sweep[0])
    seconds = sorted(r.seconds for r in rows)
    cal = calibration(rows)

    def accuracy(hits: Sequence[bool]) -> float:
        return round(sum(hits) / len(hits), 4) if hits else 1.0

    return {
        "messages": len(rows),
        "failures": sum(r.error is not None for r in rows),
        "need_types": set_prf(
            [(set(r.need_types), set(r.gold["need_types"])) for r in helpful]
        ).as_dict(),
        "need_types_by_type": by_need,
        "vulnerable": set_prf(
            [(set(r.vulnerable), set(r.gold["vulnerable"])) for r in helpful]
        ).as_dict(),
        "people_count_accuracy": accuracy(
            [r.people_count == r.gold["people_count"] for r in helpful]
        ),
        "water_level_accuracy": accuracy([r.water_level == r.gold["water_level"] for r in helpful]),
        "location_accuracy": accuracy([located_correctly(r) for r in helpful]),
        "spam": spam.as_dict(),
        "urgency_accuracy": accuracy([r.urgency == r.gold["urgency"] for r in rows]),
        "urgency_under_triage_rate": round(under / len(helpful), 4) if helpful else 0.0,
        "critical_recall": accuracy([r.urgency == "critical" for r in critical]),
        "urgency_confusion": urgency_confusion(rows),
        "duplicates": {
            **default.prf.as_dict(),
            "threshold": default.threshold,
            "gold_pairs": default.gold_pairs,
        },
        "duplicate_sweep": [{"threshold": d.threshold, **d.prf.as_dict()} for d in sweep],
        "calibration": {"edges": cal.edges, "count": cal.count, "correct": cal.correct},
        "by_language": {
            lang: {
                "messages": len(group),
                "need_types_f1": round(
                    set_prf([(set(r.need_types), set(r.gold["need_types"])) for r in group]).f1, 4
                ),
                "location_accuracy": accuracy([located_correctly(r) for r in group]),
            }
            for lang in sorted({r.lang for r in helpful})
            for group in [[r for r in helpful if r.lang == lang]]
        },
        "median_seconds": round(seconds[len(seconds) // 2], 4) if seconds else 0.0,
        "p95_seconds": round(seconds[int(len(seconds) * 0.95) - 1], 4) if seconds else 0.0,
        "language_counts": dict(Counter(r.lang for r in rows)),
    }
