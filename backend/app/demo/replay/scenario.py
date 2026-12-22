"""What happens during the replayed night: when it rains, who writes, and what they say.

Pure and seeded, so the same seed gives the same night. Every person, phone number and message
is made up. Nothing here talks to the network or the database.
"""

import math
import random
from dataclasses import dataclass
from typing import Literal

from ai.eval.generate import PHRASES, SPAM
from ai.geocoding.gazetteer import Place, load_gazetteer, nearest_area

NIGHT_SECONDS = 6 * 60 * 60  # midnight to 6 a.m.
CURVE_BUCKETS = 72  # five simulated minutes each

DUPLICATE_SHARE = 0.15
SPAM_SHARE = 0.015

# Fake numbers only: +91 90000 0xxxx. The seed uses the first thousand.
_FIRST_PHONE = 5000
MAX_MESSAGES = 4000

Channel = Literal["form", "sms", "whatsapp"]
Kind = Literal["new", "duplicate", "spam"]

# Weighted by how badly each neighbourhood has flooded before.
SEVERE_AREAS = (
    "Velachery", "Pallikaranai", "Mudichur", "Tambaram", "Perumbakkam", "Saidapet",
    "Kotturpuram", "Manali", "Ennore",
)  # fmt: skip
OTHER_AREAS = (
    "Adyar", "Madipakkam", "Semmencherry", "Perungudi", "Chromepet", "Thoraipakkam",
    "Kolathur", "Porur", "Sholinganallur", "Anna Nagar", "Mylapore", "Thiruvottiyur",
    "Vyasarpadi", "Mugalivakkam",
)  # fmt: skip
SEVERE_WEIGHT = 3.0

# How far from the middle of an area a pin may fall, in degrees (0.01 is about 1.1 km). Much
# tighter than this and unrelated households land within the duplicate detector's 500 m.
_SPREAD = 0.028
_COASTAL = {"Ennore"}  # pins stay on the landward side

# A web form carries a map pin; a text message only has the words.
_CHANNELS: tuple[Channel, ...] = ("form", "whatsapp", "sms")
_CHANNEL_WEIGHTS = (82, 12, 6)

_LANGUAGES = ("en", "tanglish", "ta")
_LANGUAGE_WEIGHTS = (30, 40, 30)

_NEEDS = ("food", "water", "rescue", "medical", "shelter", "evacuation")
_NEED_WEIGHTS = (27, 20, 24, 15, 8, 6)
_VULNERABLE = ("elderly", "child", "pregnant", "disabled")
_VULNERABLE_WEIGHTS = (45, 38, 9, 8)
_WATER = ("ankle", "knee", "waist", "chest", "above_head")

# Things people add that carry no facts the pipeline reads, so wording varies.
_EXTRAS = {
    "en": (
        "please help",
        "power gone since evening",
        "phone battery very low",
        "rain not stopping",
        "3rd cross street",
        "behind the temple",
        "blue gate house",
        "please reply",
    ),
    "tanglish": (
        "udhavi pannunga",
        "current illa",
        "phone charge kammi",
        "mazhai nikkala",
        "3rd cross street",
        "kovil pinnadi",
        "seekiram vaanga",
    ),
    "ta": (
        "தயவுசெய்து உதவுங்கள்",
        "மின்சாரம் இல்லை",
        "மழை நிற்கவில்லை",
        "மூன்றாவது குறுக்குத் தெரு",
        "கோவில் பின்புறம்",
        "சீக்கிரம் வாருங்கள்",
    ),
}


@dataclass(frozen=True)
class Incident:
    area: str
    lat: float
    lng: float
    needs: tuple[str, ...]
    vulnerable: tuple[str, ...]
    people: int | None
    water: str | None
    pinned: bool


@dataclass(frozen=True)
class Message:
    at: float  # simulated seconds after midnight
    number: int
    kind: Kind
    channel: Channel
    phone: str
    text: str
    incident: int | None  # duplicates share their original's number
    lat: float | None = None
    lng: float | None = None


@dataclass(frozen=True)
class Scenario:
    seed: int
    messages: tuple[Message, ...]  # in time order

    def curve(self) -> list[int]:
        """Messages per five simulated minutes."""
        counts = [0] * CURVE_BUCKETS
        for message in self.messages:
            counts[min(CURVE_BUCKETS - 1, int(message.at / NIGHT_SECONDS * CURVE_BUCKETS))] += 1
        return counts


def rain_mm_per_hour(sim_seconds: float) -> float:
    """A cyclone band passing over: light at midnight, heaviest at about 2:30."""
    hour = sim_seconds / 3600
    return 8 + 52 * math.exp(-(((hour - 2.6) / 1.3) ** 2))


def request_weight(sim_seconds: float) -> float:
    """Requests follow the rain by about half an hour, so they peak around 3 a.m."""
    return math.pow(rain_mm_per_hour(max(0.0, sim_seconds - 25 * 60)), 1.3)


def _arrival_times(count: int, rng: random.Random) -> list[float]:
    """`count` times spread over the night in proportion to `request_weight`."""
    step = 60.0
    total = 0.0
    cumulative: list[float] = []
    for i in range(int(NIGHT_SECONDS / step)):
        total += request_weight((i + 0.5) * step)
        cumulative.append(total)

    times: list[float] = []
    minute = 0
    for n in range(count):
        wanted = (n + rng.random()) / count * total
        while cumulative[minute] < wanted and minute < len(cumulative) - 1:
            minute += 1
        before = cumulative[minute - 1] if minute else 0.0
        times.append((minute + (wanted - before) / (cumulative[minute] - before)) * step)
    return times


def _pick(rng: random.Random, options: tuple[str, ...], weights: tuple[int, ...]) -> str:
    return rng.choices(options, weights)[0]


def _pin(place: Place, rng: random.Random, spread: float) -> tuple[float, float]:
    """A spot near the middle of the area that the map will also call by that name."""
    for _ in range(100):
        north = rng.uniform(-spread, spread)
        east = rng.uniform(-spread, spread)
        if place.name in _COASTAL:
            east = -abs(east)
        lat, lng = round(place.lat + north, 6), round(place.lng + east, 6)
        if nearest_area(lat, lng) == place.name:
            return lat, lng
    return place.lat, place.lng


def _incident(rng: random.Random, places: dict[str, Place], at: float, pinned: bool) -> Incident:
    areas = (*SEVERE_AREAS, *OTHER_AREAS)
    weights = [SEVERE_WEIGHT] * len(SEVERE_AREAS) + [1.0] * len(OTHER_AREAS)
    place = places[rng.choices(areas, weights)[0]]
    lat, lng = _pin(place, rng, _SPREAD)

    needs = {_pick(rng, _NEEDS, _NEED_WEIGHTS)}
    if rng.random() < 0.45:
        needs.add(_pick(rng, _NEEDS, _NEED_WEIGHTS))
    vulnerable = (_pick(rng, _VULNERABLE, _VULNERABLE_WEIGHTS),) if rng.random() < 0.45 else ()
    water = None
    if rng.random() < 0.65:
        # The water is deeper when it has rained harder for longer.
        depth = min(1.0, at / (3.5 * 3600))
        level = rng.triangular(0, len(_WATER) - 0.01, 0.5 + 2.8 * depth)
        water = _WATER[int(level)]
    people = rng.choice((2, 3, 4, 5, 6, 7, 8, 10, 12, 15)) if rng.random() < 0.65 else None
    return Incident(
        area=place.name,
        lat=lat,
        lng=lng,
        needs=tuple(sorted(needs)),
        vulnerable=vulnerable,
        people=people,
        water=water,
        pinned=pinned,
    )


def _write(incident: Incident, place: Place, language: str, rng: random.Random) -> str:
    pools = PHRASES[language]
    parts = [rng.choice(pools["need"][n]) for n in incident.needs]
    parts += [rng.choice(pools["vulnerable"][v]) for v in incident.vulnerable]
    if incident.water:
        parts.append(rng.choice(pools["water"][incident.water]))
    if incident.people:
        parts.append(rng.choice(pools["people"]).format(n=incident.people))
    rng.shuffle(parts)
    for _ in range(rng.choices((0, 1, 2), (40, 45, 15))[0]):
        parts.insert(rng.randrange(len(parts) + 1), rng.choice(_EXTRAS[language]))

    if language == "ta":
        name = next((a for a in place.aliases if not a.isascii()), place.name)
    else:
        latin = [a for a in place.aliases if a.isascii()]
        name = rng.choice(latin).title() if latin and rng.random() < 0.1 else place.name
    frame: str = rng.choice(pools["frames"])
    text = frame.format(place=name, body=", ".join(parts))
    # Typed in a hurry, some of it has no capitals or commas.
    if language != "ta" and rng.random() < 0.15:
        text = text.lower().replace(",", "")
    return text


def generate(count: int = 600, seed: int = 2023) -> Scenario:
    """A night of `count` messages: new incidents, repeat reports of them, and some spam."""
    if not 1 <= count <= MAX_MESSAGES:
        raise ValueError(f"count must be between 1 and {MAX_MESSAGES}")
    rng = random.Random(seed)  # noqa: S311 - the same seed must give the same night
    places = {p.name: p for p in load_gazetteer() if p.type == "neighbourhood"}
    times = _arrival_times(count, rng)

    kinds: list[Kind] = ["new"] * count
    # Spam and repeats are placed at random; the first messages are always new incidents.
    later = rng.sample(range(min(5, count), count), max(0, count - min(5, count)))
    spam_count = round(count * SPAM_SHARE)
    duplicate_count = round(count * DUPLICATE_SHARE)
    for index in later[:spam_count]:
        kinds[index] = "spam"
    for index in later[spam_count : spam_count + duplicate_count]:
        kinds[index] = "duplicate"

    messages: list[Message] = []
    incidents: list[tuple[float, int, Incident]] = []  # when, number, what
    for number, (at, kind) in enumerate(zip(times, kinds, strict=True)):
        phone = f"+91900000{_FIRST_PHONE + number:04d}"
        language = _pick(rng, _LANGUAGES, _LANGUAGE_WEIGHTS)

        if kind == "spam":
            channel: Channel = rng.choice(("sms", "whatsapp"))
            text = rng.choice(SPAM[language])
            messages.append(Message(at, number, kind, channel, phone, text, incident=None))
            continue

        if kind == "duplicate" and incidents:
            # Neighbours report the same thing within the next hour or so.
            recent = [i for i in incidents if at - i[0] <= 45 * 60] or incidents[-10:]
            _, original, incident = rng.choice(recent)
        else:
            kind, original = "new", number
            channel = rng.choices(_CHANNELS, _CHANNEL_WEIGHTS)[0]
            incident = _incident(rng, places, at, pinned=channel == "form")
            incidents.append((at, number, incident))

        lat = lng = None
        if incident.pinned:
            channel = "form"
            # The same house or the one next door: within about fifty metres.
            jitter = 0.0004 if kind == "duplicate" else 0.0
            lat = round(incident.lat + rng.uniform(-jitter, jitter), 6)
            lng = round(incident.lng + rng.uniform(-jitter, jitter), 6)
        elif kind == "duplicate":
            channel = rng.choice(("sms", "whatsapp"))
        text = _write(incident, places[incident.area], language, rng)
        messages.append(Message(at, number, kind, channel, phone, text, original, lat, lng))

    return Scenario(seed, tuple(messages))
