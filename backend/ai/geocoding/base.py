from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class GeocodeResult:
    lat: float
    lng: float
    confidence: float  # 0 to 1; a name locates a neighbourhood, not a house, so stays below 1
    display_name: str
    source: str


class Geocoder(Protocol):
    async def geocode(self, text: str) -> GeocodeResult | None: ...
