"""OpenStreetMap's Nominatim, bounded to Chennai, politely.

The public server allows one request a second and asks for a real User-Agent. Answers are
cached for 30 days, and a shared Redis lock keeps every worker under the limit together.
"""

import asyncio
import hashlib
import json
from typing import Any

import httpx
import structlog
from redis.asyncio import Redis

from ai.geocoding.base import GeocodeResult

log = structlog.get_logger(__name__)

USER_AGENT = "ReliefGrid/0.1 (portfolio project)"
# left, top, right, bottom around Chennai
VIEWBOX = "80.0,13.25,80.35,12.75"
CACHE_SECONDS = 30 * 24 * 3600
MIN_GAP_MS = 1000
MAX_CONFIDENCE = 0.7  # a search hit is a guess about a place, never a surveyed point


class NominatimGeocoder:
    def __init__(
        self,
        redis: Redis,
        base_url: str = "https://nominatim.openstreetmap.org",
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._redis = redis
        self._url = f"{base_url.rstrip('/')}/search"
        self._client = client or httpx.AsyncClient()

    async def geocode(self, text: str) -> GeocodeResult | None:
        query = " ".join(text.split())
        if len(query) < 3:
            return None
        key = "geocode:nominatim:" + hashlib.sha256(query.casefold().encode()).hexdigest()
        cached = await self._redis.get(key)
        if cached is not None:
            data = json.loads(cached)
            return None if data is None else GeocodeResult(**data)

        result, answered = await self._lookup(query)
        if answered:  # a failed call is not cached, so a later message can try again
            stored = None if result is None else result.__dict__
            await self._redis.set(key, json.dumps(stored), ex=CACHE_SECONDS)
        return result

    async def _lookup(self, query: str) -> tuple[GeocodeResult | None, bool]:
        """The result, and whether the server really answered."""
        await self._wait_for_turn()
        try:
            response = await self._client.get(
                self._url,
                params={
                    "q": query,
                    "format": "jsonv2",
                    "viewbox": VIEWBOX,
                    "bounded": 1,
                    "countrycodes": "in",
                    "limit": 1,
                },
                headers={"User-Agent": USER_AGENT},
                timeout=10.0,
            )
            response.raise_for_status()
            hits: list[dict[str, Any]] = response.json()
        except (httpx.HTTPError, ValueError) as error:
            # The query is not logged: it is what a person wrote.
            log.warning("geocoder.nominatim_failed", error_type=type(error).__name__)
            return None, False
        if not hits:
            return None, True
        hit = hits[0]
        importance = float(hit.get("importance", 0.3))
        found = GeocodeResult(
            lat=float(hit["lat"]),
            lng=float(hit["lon"]),
            confidence=round(min(MAX_CONFIDENCE, 0.4 + importance * 0.4), 2),
            display_name=str(hit.get("display_name", query))[:200],
            source="nominatim",
        )
        return found, True

    async def _wait_for_turn(self) -> None:
        # One holder per second across all workers.
        # The lock lives in Redis and is shared by every worker, so an Event would not help.
        while not await self._redis.set(  # noqa: ASYNC110
            "geocode:nominatim:turn", "1", nx=True, px=MIN_GAP_MS
        ):
            await asyncio.sleep(0.1)
