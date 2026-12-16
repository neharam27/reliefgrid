"""The places we know first, then the wider map, then nothing."""

from ai.geocoding.base import Geocoder, GeocodeResult
from ai.geocoding.gazetteer import (
    EXACT_LANDMARK_CONFIDENCE,
    EXACT_NEIGHBOURHOOD_CONFIDENCE,
    find_mention,
    fuzzy_find,
)


class GazetteerGeocoder:
    """Offline. Exact names and aliases first, then close misspellings."""

    async def geocode(self, text: str) -> GeocodeResult | None:
        found = find_mention(text)
        if found is not None:
            place, _ = found
            confidence = (
                EXACT_LANDMARK_CONFIDENCE
                if place.type == "landmark"
                else EXACT_NEIGHBOURHOOD_CONFIDENCE
            )
            return GeocodeResult(place.lat, place.lng, confidence, place.name, "gazetteer")
        close = fuzzy_find(text)
        if close is not None:
            place, similarity = close
            # A misspelling is less certain than the exact name, in proportion to how far off.
            confidence = round(EXACT_NEIGHBOURHOOD_CONFIDENCE * similarity, 2)
            return GeocodeResult(place.lat, place.lng, confidence, place.name, "gazetteer-fuzzy")
        return None


class ChainGeocoder:
    def __init__(self, *geocoders: Geocoder) -> None:
        self._geocoders = geocoders

    async def geocode(self, text: str) -> GeocodeResult | None:
        for geocoder in self._geocoders:
            result = await geocoder.geocode(text)
            if result is not None:
                return result
        return None
