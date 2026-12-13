"""The bundled Chennai place list. Fuzzy geocoding on top of it arrives in Phase 4."""

import csv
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
