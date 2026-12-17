"""The bundled Chennai place list. Fuzzy geocoding on top of it arrives in Phase 4."""

import csv
import math
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal, cast

DATA_FILE = Path(__file__).parent / "data" / "chennai_gazetteer.csv"

PlaceType = Literal["neighbourhood", "landmark"]


@dataclass(frozen=True)
class Place:
    name: str
    aliases: tuple[str, ...]
    lat: float
    lng: float
    type: PlaceType


@lru_cache
def load_gazetteer() -> tuple[Place, ...]:
    with DATA_FILE.open(encoding="utf-8", newline="") as handle:
        return tuple(
            Place(
                name=row["name"],
                # NFC, so Tamil typed on different keyboards compares equal.
                aliases=tuple(
                    unicodedata.normalize("NFC", alias)
                    for alias in row["aliases"].split("|")
                    if alias
                ),
                lat=float(row["lat"]),
                lng=float(row["lng"]),
                type=cast(PlaceType, row["type"]),
            )
            for row in csv.DictReader(handle)
        )


_PUNCTUATION = re.compile(r"[.,;:!?()\-/]+")
_NEAREST_AREA_LIMIT_KM = 5.0


def _normalise(text: str) -> str:
    folded = unicodedata.normalize("NFC", text).casefold()
    return " ".join(_PUNCTUATION.sub(" ", folded).split())


def _mentions(haystack: str, label: str) -> bool:
    # Tamil takes suffixes on place names, so it matches as a substring. Latin text
    # must match whole words, or "padi" would be found inside other words.
    if not label.isascii():
        return label in haystack
    return re.search(rf"(?<![a-z0-9]){re.escape(label)}(?![a-z0-9])", haystack) is not None


def find_mention(text: str) -> tuple[Place, str] | None:
    """The place whose longest name or alias appears in the text, and the words that matched."""
    haystack = _normalise(text)
    matches = [
        (len(label), place, label)
        for place in load_gazetteer()
        for label in map(_normalise, (place.name, *place.aliases))
        if _mentions(haystack, label)
    ]
    if not matches:
        return None
    _, place, label = max(matches, key=lambda match: match[0])
    return place, label


def find_place(text: str) -> Place | None:
    """The place whose longest name or alias appears in the text."""
    found = find_mention(text)
    return None if found is None else found[0]


def _distance_km(lat: float, lng: float, place: Place) -> float:
    # Flat-earth approximation, plenty accurate across one city.
    east = (place.lng - lng) * math.cos(math.radians(lat))
    return 111.2 * math.hypot(place.lat - lat, east)


# Greater Chennai with a margin, as (south, north) and (west, east). A pin beyond it is far more
# likely to be a slip of the thumb than a real location, so a person checks it.
_SERVICE_LAT = (12.65, 13.40)
_SERVICE_LNG = (79.85, 80.45)


def in_service_area(lat: float, lng: float) -> bool:
    return _SERVICE_LAT[0] <= lat <= _SERVICE_LAT[1] and _SERVICE_LNG[0] <= lng <= _SERVICE_LNG[1]


def nearest_area(lat: float, lng: float) -> str | None:
    """The closest neighbourhood, or None when the point is well outside the city."""
    areas = [p for p in load_gazetteer() if p.type == "neighbourhood"]
    closest = min(areas, key=lambda place: _distance_km(lat, lng, place))
    return closest.name if _distance_km(lat, lng, closest) <= _NEAREST_AREA_LIMIT_KM else None


def search_places(query: str, limit: int = 8) -> list[Place]:
    """Places whose name or alias contains the query. Those that start with it come first."""
    wanted = _normalise(query)
    if len(wanted) < 2:
        return []
    ranked: list[tuple[int, str, Place]] = []
    for place in load_gazetteer():
        labels = [_normalise(label) for label in (place.name, *place.aliases)]
        if any(label.startswith(wanted) for label in labels):
            ranked.append((0, place.name, place))
        elif any(wanted in label for label in labels):
            ranked.append((1, place.name, place))
    return [place for _, _, place in sorted(ranked, key=lambda item: item[:2])[:limit]]


# ---- fuzzy lookup ----------------------------------------------------------------------

EXACT_NEIGHBOURHOOD_CONFIDENCE = 0.75
EXACT_LANDMARK_CONFIDENCE = 0.9
FUZZY_MIN_SCORE = 86
_FUZZY_MIN_LENGTH = 5  # shorter names are too easy to match by accident
_MAX_PHRASE_WORDS = 3


@lru_cache
def _latin_labels() -> tuple[tuple[str, Place], ...]:
    return tuple(
        (label, place)
        for place in load_gazetteer()
        for label in map(_normalise, (place.name, *place.aliases))
        if label.isascii() and len(label) >= _FUZZY_MIN_LENGTH
    )


def fuzzy_find(text: str) -> tuple[Place, float] | None:
    """The place whose name best matches a phrase in the text despite spelling mistakes.

    Returns the place and a 0-1 similarity. Only Latin-script names are compared: Tamil
    spellings vary in ways a character comparison cannot judge.
    """
    from rapidfuzz import fuzz

    words = _normalise(text).split()
    best: tuple[float, Place] | None = None
    for size in range(1, _MAX_PHRASE_WORDS + 1):
        for start in range(len(words) - size + 1):
            phrase = " ".join(words[start : start + size])
            if len(phrase) < _FUZZY_MIN_LENGTH:
                continue
            for label, place in _latin_labels():
                score = fuzz.ratio(phrase, label)
                if score >= FUZZY_MIN_SCORE and (best is None or score > best[0]):
                    best = (score, place)
    return None if best is None else (best[1], best[0] / 100)
