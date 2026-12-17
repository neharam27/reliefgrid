import json
import math
import sys
from typing import Any

import httpx
import pytest
import respx

from ai.embeddings import build_embedder, fastembed
from ai.embeddings.base import DIMENSIONS
from ai.embeddings.fake import FakeEmbedder
from ai.embeddings.openai import API_URL as EMBED_URL
from ai.embeddings.openai import OpenAIEmbedder
from ai.geocoding.base import GeocodeResult
from ai.geocoding.chain import ChainGeocoder, GazetteerGeocoder
from ai.geocoding.gazetteer import in_service_area, load_gazetteer
from ai.geocoding.nominatim import VIEWBOX, NominatimGeocoder
from ai.providers.base import ProviderError
from app.config import Settings


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


async def test_fake_embedder_is_deterministic_and_normalised() -> None:
    [a, b] = await FakeEmbedder().embed(["Adyar flood", "Adyar flood"])
    assert a == b
    assert len(a) == DIMENSIONS
    assert math.isclose(math.sqrt(sum(x * x for x in a)), 1.0, rel_tol=1e-9)


async def test_similar_text_is_closer_than_unrelated_text() -> None:
    near_a, near_b, far = await FakeEmbedder().embed(
        [
            "Elderly man alone in Kotturpuram near the bridge, water entering the house",
            "Elderly man alone in Kotturpuram close to the bridge, water entering house",
            "Two people need blankets in Manali",
        ]
    )
    assert cosine(near_a, near_b) > 0.8
    assert cosine(near_a, far) < 0.3


async def test_fake_embedder_handles_tamil_and_empty_text() -> None:
    [tamil, empty] = await FakeEmbedder().embed(["வேளச்சேரி வெள்ளம்", ""])
    assert len(tamil) == DIMENSIONS
    assert len(empty) == DIMENSIONS


@respx.mock
async def test_openai_embedder_asks_for_384_dimensions() -> None:
    vectors = [
        {"index": 1, "embedding": [0.2] * DIMENSIONS},
        {"index": 0, "embedding": [0.1] * DIMENSIONS},
    ]
    route = respx.post(EMBED_URL).mock(return_value=httpx.Response(200, json={"data": vectors}))
    result = await OpenAIEmbedder("k").embed(["a", "b"])
    assert result[0][0] == 0.1  # put back in request order
    body: dict[str, Any] = json.loads(route.calls.last.request.content)
    assert body["dimensions"] == 384


@respx.mock
async def test_openai_embedder_rejects_the_wrong_shape() -> None:
    respx.post(EMBED_URL).mock(
        return_value=httpx.Response(200, json={"data": [{"index": 0, "embedding": [0.1] * 10}]})
    )
    with pytest.raises(ProviderError, match="shape"):
        await OpenAIEmbedder("k").embed(["a"])


def test_embedder_is_chosen_from_settings() -> None:
    assert isinstance(build_embedder(Settings(embedder="fake")), FakeEmbedder)
    with pytest.raises(ProviderError):
        build_embedder(Settings(embedder="openai", openai_api_key=None))


def test_fastembed_is_optional() -> None:
    pytest.importorskip("fastembed")
    # Importing is cheap; loading the model needs a download, so it is not done in unit tests.
    from ai.embeddings import fastembed

    assert fastembed.MODEL.endswith("paraphrase-multilingual-MiniLM-L12-v2")


@pytest.mark.parametrize(
    ("text", "name", "min_confidence"),
    [
        ("water at Velachery 3rd street", "Velachery", 0.75),
        ("வேளச்சேரியில் தண்ணீர்", "Velachery", 0.75),
        ("near Marina Beach", "Marina Beach", 0.9),
        ("Pallikaranai marsh road", "Pallikaranai Marsh", 0.9),
    ],
)
async def test_gazetteer_finds_exact_names(text: str, name: str, min_confidence: float) -> None:
    result = await GazetteerGeocoder().geocode(text)
    assert result is not None
    assert result.display_name == name
    assert result.confidence >= min_confidence
    assert result.source == "gazetteer"


async def test_a_misspelt_name_is_found_with_lower_confidence() -> None:
    exact = await GazetteerGeocoder().geocode("Kotturpuram near bridge")
    close = await GazetteerGeocoder().geocode("Kotturpurm near bridge")
    assert exact is not None and close is not None
    assert close.display_name == "Kotturpuram"
    assert close.source == "gazetteer-fuzzy"
    assert close.confidence < exact.confidence


@pytest.mark.parametrize("text", ["somewhere unknown", "help please", "ok", ""])
async def test_unknown_text_is_not_located(text: str) -> None:
    assert await GazetteerGeocoder().geocode(text) is None


class FakeRedis:
    """Just the calls the geocoder uses."""

    def __init__(self) -> None:
        self.store: dict[str, str] = {}
        self.turns = 0

    async def get(self, key: str) -> str | None:
        return self.store.get(key)

    async def set(
        self, key: str, value: str, ex: int | None = None, nx: bool = False, px: int | None = None
    ) -> bool:
        if key == "geocode:nominatim:turn":
            self.turns += 1
            return True
        self.store[key] = value
        return True


HIT = [{"lat": "13.0", "lon": "80.2", "display_name": "Some Hall, Chennai", "importance": 0.5}]


@respx.mock
async def test_nominatim_is_bounded_polite_and_cached() -> None:
    redis = FakeRedis()
    route = respx.get("https://nominatim.example/search").mock(
        return_value=httpx.Response(200, json=HIT)
    )
    geocoder = NominatimGeocoder(redis, "https://nominatim.example")  # type: ignore[arg-type]

    first = await geocoder.geocode("Some Hall near the school")
    second = await geocoder.geocode("some hall  near the school")

    assert first == second
    assert first is not None and first.source == "nominatim"
    assert first.confidence <= 0.7
    assert route.call_count == 1  # the second answer came from the cache
    request = route.calls.last.request
    assert request.headers["user-agent"].startswith("ReliefGrid/")
    assert request.url.params["bounded"] == "1"
    assert request.url.params["viewbox"] == VIEWBOX
    assert request.url.params["countrycodes"] == "in"
    assert redis.turns == 1


@respx.mock
async def test_nominatim_failure_is_not_cached_and_does_not_raise() -> None:
    redis = FakeRedis()
    route = respx.get("https://nominatim.example/search").mock(
        side_effect=[httpx.Response(503), httpx.Response(200, json=HIT)]
    )
    geocoder = NominatimGeocoder(redis, "https://nominatim.example")  # type: ignore[arg-type]
    assert await geocoder.geocode("Some Hall") is None
    assert await geocoder.geocode("Some Hall") is not None
    assert route.call_count == 2


@respx.mock
async def test_nominatim_remembers_that_nothing_was_found() -> None:
    redis = FakeRedis()
    route = respx.get("https://nominatim.example/search").mock(
        return_value=httpx.Response(200, json=[])
    )
    geocoder = NominatimGeocoder(redis, "https://nominatim.example")  # type: ignore[arg-type]
    assert await geocoder.geocode("Nowhere Hall") is None
    assert await geocoder.geocode("Nowhere Hall") is None
    assert route.call_count == 1


async def test_chain_tries_each_geocoder_in_turn() -> None:
    class Never:
        async def geocode(self, text: str) -> GeocodeResult | None:
            return None

    class Always:
        async def geocode(self, text: str) -> GeocodeResult | None:
            return GeocodeResult(1.0, 2.0, 0.5, "x", "always")

    found = await ChainGeocoder(Never(), Always()).geocode("anything")
    assert found is not None and found.source == "always"
    assert await ChainGeocoder(Never()).geocode("anything") is None
    gazetteer_first = await ChainGeocoder(GazetteerGeocoder(), Always()).geocode("Adyar")
    assert gazetteer_first is not None and gazetteer_first.source == "gazetteer"


def test_every_listed_place_is_inside_the_service_area() -> None:
    assert all(in_service_area(p.lat, p.lng) for p in load_gazetteer())
    assert not in_service_area(12.97, 77.59)  # Bengaluru


def test_asking_for_fastembed_without_it_says_what_to_do(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "fastembed", None)  # as in the Docker image
    fastembed._model.cache_clear()
    with pytest.raises(ProviderError, match="uv sync --extra embeddings"):
        build_embedder(Settings(embedder="fastembed"))
