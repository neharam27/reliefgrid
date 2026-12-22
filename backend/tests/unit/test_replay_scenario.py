"""The replayed night: repeatable, shaped like a storm, and readable by the real pipeline."""

import math
import re
from collections import Counter

import pytest

from ai.embeddings.fake import embed_one
from ai.geocoding.gazetteer import find_mention, nearest_area
from ai.providers.fake import FakeProvider
from app.demo.replay import scenario
from app.intake.schemas import FormSubmission, WebhookMessage


@pytest.fixture(scope="module")
def night() -> scenario.Scenario:
    return scenario.generate(600, seed=2023)


def test_the_same_seed_gives_the_same_night(night: scenario.Scenario) -> None:
    assert scenario.generate(600, seed=2023) == night
    assert scenario.generate(600, seed=2024) != night


def test_about_a_sixth_are_repeats_and_a_few_are_spam(night: scenario.Scenario) -> None:
    kinds = Counter(m.kind for m in night.messages)
    assert kinds["duplicate"] == 90
    assert kinds["spam"] == 9
    originals = {m.number for m in night.messages if m.kind == "new"}
    assert all(m.incident in originals for m in night.messages if m.kind == "duplicate")


def test_a_repeat_comes_from_someone_else_after_the_first_report(night: scenario.Scenario) -> None:
    first = {m.number: m for m in night.messages if m.kind == "new"}
    for repeat in (m for m in night.messages if m.kind == "duplicate"):
        assert repeat.incident is not None
        assert repeat.at >= first[repeat.incident].at
        assert repeat.phone != first[repeat.incident].phone


def test_every_phone_number_is_made_up_and_different(night: scenario.Scenario) -> None:
    phones = [m.phone for m in night.messages]
    assert len(set(phones)) == len(phones)
    assert all(re.fullmatch(r"\+91900000\d{4}", phone) for phone in phones)
    largest = scenario.generate(scenario.MAX_MESSAGES, seed=1).messages
    assert all(re.fullmatch(r"\+91900000\d{4}", m.phone) for m in largest)


def test_requests_follow_the_rain_and_peak_around_three(night: scenario.Scenario) -> None:
    times = [m.at for m in night.messages]
    assert times == sorted(times)
    assert times[0] >= 0
    assert times[-1] < scenario.NIGHT_SECONDS

    hourly = Counter(int(t // 3600) for t in times)
    assert hourly[2] + hourly[3] > 2 * (hourly[0] + hourly[5])
    curve = night.curve()
    assert sum(curve) == 600 and len(curve) == scenario.CURVE_BUCKETS
    smoothed = [sum(curve[max(0, i - 3) : i + 4]) for i in range(len(curve))]
    peak_hour = smoothed.index(max(smoothed)) / 12
    assert 2.3 <= peak_hour <= 3.7


def test_the_worst_hit_neighbourhoods_send_the_most(night: scenario.Scenario) -> None:
    areas: Counter[str] = Counter()
    for message in night.messages:
        found = find_mention(message.text)
        if found and message.kind == "new":
            areas[found[0].name] += 1
    per_severe = sum(areas[a] for a in scenario.SEVERE_AREAS) / len(scenario.SEVERE_AREAS)
    per_other = sum(areas[a] for a in scenario.OTHER_AREAS) / len(scenario.OTHER_AREAS)
    assert per_severe > 2 * per_other


def test_a_pin_falls_where_the_message_says_it_is(night: scenario.Scenario) -> None:
    for message in night.messages:
        found = find_mention(message.text)
        if message.lat is not None and message.lng is not None and found:
            assert nearest_area(message.lat, message.lng) == found[0].name, message.text


def test_all_three_languages_are_used(night: scenario.Scenario) -> None:
    tamil = sum(any("\u0b80" <= c <= "\u0bff" for c in m.text) for m in night.messages)
    assert 0.2 < tamil / len(night.messages) < 0.45
    assert any("irukom" in m.text for m in night.messages)
    assert any("please" in m.text for m in night.messages)


def test_the_api_accepts_every_message(night: scenario.Scenario) -> None:
    for message in night.messages:
        if message.channel == "form":
            FormSubmission.model_validate(
                {
                    "phone": message.phone,
                    "description": message.text,
                    "lat": message.lat,
                    "lng": message.lng,
                }
            )
        else:
            assert message.lat is None
            WebhookMessage.model_validate(
                {"from": message.phone, "body": message.text, "message_id": "x"}
            )


def test_the_pipeline_finds_the_repeats_without_merging_everything(
    night: scenario.Scenario,
) -> None:
    """The detector's own rule (similar words within 500 m), run over the whole night."""
    provider = FakeProvider()
    seen: list[tuple[list[float], tuple[float, float], int | None]] = []
    flagged: Counter[str] = Counter()
    total: Counter[str] = Counter()
    for message in night.messages:
        extraction = provider.read(message.text)
        if extraction.is_spam:
            continue
        found = find_mention(message.text)
        assert message.lat is not None or found, message.text
        if message.lat is not None and message.lng is not None:
            point = (message.lat, message.lng)
        else:
            assert found
            point = (found[0].lat, found[0].lng)
        vector = embed_one(f"{extraction.summary_en} | {extraction.location_text}")
        near = [
            sum(a * b for a, b in zip(vector, other, strict=True))
            for other, at, _ in seen
            if math.hypot((at[0] - point[0]) * 111.2, (at[1] - point[1]) * 108.4) <= 0.5
        ]
        total[message.kind] += 1
        flagged[message.kind] += bool(near) and max(near) >= 0.85
        seen.append((vector, point, message.incident))

    assert flagged["duplicate"] / total["duplicate"] >= 0.85
    assert flagged["new"] / total["new"] <= 0.10


@pytest.mark.parametrize("count", [0, scenario.MAX_MESSAGES + 1])
def test_an_impossible_size_is_refused(count: int) -> None:
    with pytest.raises(ValueError, match="count must be between"):
        scenario.generate(count)
