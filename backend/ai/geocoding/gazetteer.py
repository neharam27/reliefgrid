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


def find_place(text: str) -> Place | None:
    """The place whose longest name or alias appears in the text."""
    haystack = _normalise(text)
    matches = [
        (len(label), place)
        for place in load_gazetteer()
        for label in map(_normalise, (place.name, *place.aliases))
        if _mentions(haystack, label)
    ]
    return max(matches, key=lambda match: match[0])[1] if matches else None


def _distance_km(lat: float, lng: float, place: Place) -> float:
    # Flat-earth approximation, plenty accurate across one city.
    east = (place.lng - lng) * math.cos(math.radians(lat))
    return 111.2 * math.hypot(place.lat - lat, east)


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
