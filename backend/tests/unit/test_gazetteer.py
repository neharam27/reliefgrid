"""The bundled place list is complete, unambiguous and inside Chennai."""

import re

import pytest

from ai.geocoding.gazetteer import find_place, load_gazetteer, nearest_area

# The Nominatim viewbox from the plan, widened south to include Kelambakkam.
SOUTH, NORTH, WEST, EAST = 12.75, 13.25, 80.0, 80.35
TAMIL = re.compile(r"[஀-௿]")

PLAN_AREAS = """Velachery,Pallikaranai,Mudichur,Tambaram,Perumbakkam,Semmencherry,Saidapet,
Kotturpuram,Manali,Ennore,Madipakkam,Thoraipakkam,Perungudi,Sholinganallur,Adyar,Ekkatuthangal,
Ashok Nagar,KK Nagar,T Nagar,Mylapore,Kodambakkam,Anna Nagar,Kolathur,Vyasarpadi,Pulianthope,
Royapuram,Thiruvottiyur,Porur,Valasaravakkam,Mugalivakkam"""


def test_gazetteer_has_at_least_sixty_places() -> None:
    assert len(load_gazetteer()) >= 60


def test_gazetteer_includes_every_area_in_the_plan() -> None:
    names = {place.name for place in load_gazetteer()}
    assert {area.strip() for area in PLAN_AREAS.split(",")} <= names


def test_gazetteer_names_and_aliases_are_unambiguous() -> None:
    seen: dict[str, str] = {}
    for place in load_gazetteer():
        for label in (place.name, *place.aliases):
            key = label.casefold()
            assert seen.setdefault(key, place.name) == place.name, f"{label} is used twice"


def test_gazetteer_every_place_has_a_tamil_alias() -> None:
    missing = [p.name for p in load_gazetteer() if not any(TAMIL.search(a) for a in p.aliases)]
    assert missing == []


def test_gazetteer_coordinates_are_inside_chennai() -> None:
    outside = [
        p.name for p in load_gazetteer() if not (SOUTH <= p.lat <= NORTH and WEST <= p.lng <= EAST)
    ]
    assert outside == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("3rd Street, Velachery", "Velachery"),
        ("near VELACHERI bus stop", "Velachery"),
        ("முடிச்சூர் லட்சுமி நகர்", "Mudichur"),
        ("வேளச்சேரியில் தண்ணீர்", "Velachery"),
        ("opposite Velachery Lake", "Velachery Lake"),
        ("T.Nagar, second floor", "T Nagar"),
        ("we are on the maadi, no food", None),
        ("somewhere in Madurai", None),
    ],
)
def test_find_place_matches_names_and_aliases(text: str, expected: str | None) -> None:
    place = find_place(text)
    assert (place.name if place else None) == expected


def test_nearest_area_is_empty_far_outside_the_city() -> None:
    assert nearest_area(12.9815, 80.218) == "Velachery"
    assert nearest_area(9.92, 78.12) is None
