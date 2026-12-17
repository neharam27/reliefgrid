"""Reading one raw message: extract, locate, embed and score. Nothing here touches the database.

Writing the result, grouping duplicates and choosing a status happen in the worker, in one
transaction, so that a crash half way leaves nothing behind.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from ai.embeddings.base import Embedder
from ai.geocoding.base import Geocoder, GeocodeResult
from ai.geocoding.gazetteer import in_service_area, nearest_area
from ai.providers.base import FormFields, LLMProvider
from ai.schemas import Extraction
from ai.urgency_rules import score
from app.db.geo import make_point
from app.db.models import UrgencyLevel

SPAM_CONFIDENCE = 0.8
OUTSIDE_AREA_CONFIDENCE = 0.3
StepHook = Callable[[str, dict[str, Any]], Awaitable[None]]


async def _ignore(step: str, detail: dict[str, Any]) -> None:
    return None


@dataclass
class Analysis:
    extraction: Extraction
    geocode: GeocodeResult | None
    embedding: list[float] | None
    urgency: UrgencyLevel
    urgency_reasons: list[str]
    fields: dict[str, Any] = field(default_factory=dict)

    @property
    def lat(self) -> float | None:
        return None if self.geocode is None else self.geocode.lat

    @property
    def lng(self) -> float | None:
        return None if self.geocode is None else self.geocode.lng


class Analyser:
    def __init__(self, provider: LLMProvider, embedder: Embedder, geocoder: Geocoder) -> None:
        self.provider = provider
        self.embedder = embedder
        self.geocoder = geocoder

    async def analyse(
        self,
        text: str,
        form: FormFields | None = None,
        *,
        pin: tuple[float, float] | None = None,
        fallback_phone: str | None = None,
        on_step: StepHook = _ignore,
    ) -> Analysis:
        extraction = await self.provider.extract(text, form)
        await on_step("extracted", {"provider": self.provider.name, "spam": extraction.is_spam})

        spam = extraction.is_spam and extraction.confidence >= SPAM_CONFIDENCE
        geocode = await self._locate(text, extraction, pin)
        await on_step("geocoded", {"found": geocode is not None})

        embedding = None
        if not spam:
            where = extraction.location_text or (geocode.display_name if geocode else "")
            embedding = (await self.embedder.embed([f"{extraction.summary_en} | {where}"]))[0]

        if spam:
            urgency, reasons = UrgencyLevel.LOW, ["Looks like spam, not a request for help"]
        else:
            urgency, reasons = score(
                extraction.need_types,
                extraction.vulnerable,
                extraction.people_count,
                extraction.water_level,
            )
        await on_step("scored", {"urgency": urgency.value})

        analysis = Analysis(extraction, geocode, embedding, urgency, reasons)
        analysis.fields = _columns(analysis, text, fallback_phone)
        return analysis

    async def _locate(
        self, text: str, extraction: Extraction, pin: tuple[float, float] | None
    ) -> GeocodeResult | None:
        if pin is not None:
            # A pin is normally certain. One far from the city is not.
            confidence = 1.0 if in_service_area(*pin) else OUTSIDE_AREA_CONFIDENCE
            return GeocodeResult(pin[0], pin[1], confidence, "pinned on the map", "pin")
        for query in (extraction.location_text, text):
            if query:
                found = await self.geocoder.geocode(query)
                if found is not None:
                    return found
        return None


def _columns(analysis: Analysis, text: str, fallback_phone: str | None) -> dict[str, Any]:
    """The help_requests columns this analysis decides."""
    e = analysis.extraction
    g = analysis.geocode
    columns: dict[str, Any] = {
        "description": text,
        "contact_phone": e.contact_phone or fallback_phone,
        "location_text": e.location_text,
        "need_types": list(e.need_types),
        "people_count": e.people_count,
        "vulnerable": list(e.vulnerable),
        "water_level": e.water_level,
        "summary_en": e.summary_en,
        "ai_confidence": e.confidence,
        "ai_evidence": dict(e.evidence) or None,
        "is_spam": e.is_spam and e.confidence >= SPAM_CONFIDENCE,
        "urgency": analysis.urgency,
        "urgency_reasons": analysis.urgency_reasons,
        "embedding": analysis.embedding,
    }
    if g is not None:
        columns |= {
            "location": make_point(g.lat, g.lng),
            "area": nearest_area(g.lat, g.lng),
            "geocode_confidence": g.confidence,
            "geocode_source": g.source,
        }
    return columns
