"""The public status page must never reveal who asked for help, or exactly where."""

import json
import re
import uuid
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import RequestStatus
from tests import factories

S = RequestStatus

# Keys that identify a person, a message, a request or a precise place.
FORBIDDEN_KEYS = {
    "id", "uuid", "phone", "contact_phone", "sender_phone", "email", "name", "description",
    "summary", "summary_en", "body", "message", "address", "location", "location_text",
    "lat", "lng", "latitude", "longitude", "tracking_code", "claimed_by", "volunteer",
    "need_types", "vulnerable", "people_count", "raw_message_id", "cluster_id", "trace_id",
}  # fmt: skip
PHONE = re.compile(r"\+?\d[\d\s\-()]{8,}\d")
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)
SECRET_PHONE = "+919000099999"
SECRET_TEXT = "Meenakshi Sundaram lives behind the temple, water at the door"


def walk(node: Any, path: str = "$") -> list[tuple[str, Any]]:
    """Every key and every leaf value, with where it was found."""
    found: list[tuple[str, Any]] = []
    if isinstance(node, dict):
        for key, value in node.items():
            found.append((f"{path}.{key}#key", key))
            found.extend(walk(value, f"{path}.{key}"))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            found.extend(walk(value, f"{path}[{index}]"))
    else:
        found.append((path, node))
    return found


async def test_the_response_holds_no_personal_data_or_exact_places(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    for status in (S.OPEN, S.OPEN, S.CLAIMED, S.EN_ROUTE, S.ON_SITE, S.RESOLVED):
        await factories.make_request(
            db,
            status=status,
            area="Velachery",
            contact_phone=SECRET_PHONE,
            description=SECRET_TEXT,
            location_text="Door 4, Gandhi Street, behind the temple",
            summary_en=SECRET_TEXT,
        )
    await factories.make_camp(db, name="Velachery Corporation School", area="Velachery")
    await db.commit()

    response = await client.get("/api/v1/public/status")
    assert response.status_code == 200
    body = response.json()
    assert body["areas"], "the test needs something to inspect"

    assert leaks(body, response.text) == []


def leaks(body: Any, text: str) -> list[str]:
    """Everything in a response that must not be public."""
    found: list[str] = []
    leaves = walk(body)
    for path, value in leaves:
        if path.endswith("#key") and value in FORBIDDEN_KEYS:
            found.append(f"{path}: forbidden key")
    for secret in (SECRET_PHONE, "Meenakshi", "Gandhi Street", "temple"):
        if secret in text:
            found.append(f"text contains {secret!r}")
    for path, value in leaves:
        if path.endswith("#key") or path == "$.updated_at":  # the one timestamp
            continue
        if isinstance(value, str) and PHONE.search(value):
            found.append(f"{path} looks like a phone number")
        if isinstance(value, str) and UUID.search(value):
            found.append(f"{path} looks like an id")
        # Two decimals is about a kilometre: a neighbourhood, never a house.
        if isinstance(value, float) and round(value, 2) != value:
            found.append(f"{path} is too precise")
    return found


def test_the_privacy_check_catches_each_kind_of_leak() -> None:
    leaky = {
        "areas": [{"area": "Velachery", "lat": 12.981512, "contact": SECRET_PHONE}],
        "camps": [{"camp": "Camp", "id": str(uuid.uuid4())}],
    }
    found = leaks(leaky, json.dumps(leaky))
    for kind in (
        "forbidden key",
        "too precise",
        "phone number",
        "looks like an id",
        "text contains",
    ):
        assert any(kind in line for line in found), (kind, found)


async def test_only_approved_requests_are_counted_by_area(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    for status, area in [
        (S.OPEN, "Velachery"),
        (S.OPEN, "Velachery"),
        (S.CLAIMED, "Velachery"),
        (S.ON_SITE, "Tambaram"),
        (S.OPEN, None),
        (S.RESOLVED, "Tambaram"),
        # Not yet checked by a person, or not real: never published.
        (S.NEEDS_REVIEW, "Velachery"),
        (S.REJECTED, "Velachery"),
        (S.MERGED, "Velachery"),
        (S.UNREACHABLE, "Velachery"),
    ]:
        await factories.make_request(db, status=status, area=area)
    await db.commit()

    body = (await client.get("/api/v1/public/status")).json()
    assert body["totals"] == {
        "waiting": 3,
        "being_helped": 2,
        "resolved": 1,
        "camps_open": 0,
        "camps_with_space": 0,
    }
    areas = {a["area"]: a for a in body["areas"]}
    assert (areas["Velachery"]["waiting"], areas["Velachery"]["being_helped"]) == (2, 1)
    assert (areas["Tambaram"]["waiting"], areas["Tambaram"]["being_helped"]) == (0, 1)
    assert areas["Velachery"]["centre_lat"] == 12.98
    assert areas[None]["centre_lat"] is None
    assert body["areas"][0]["area"] == "Velachery"  # busiest first


async def test_camp_space_is_a_bucket_not_a_number(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    for name, capacity, occupancy, is_open in [
        ("Roomy", 100, 40, True),
        ("Almost", 100, 85, True),
        ("Packed", 100, 100, True),
        ("Over", 100, 110, True),
        ("Shut", 100, 10, False),
    ]:
        await factories.make_camp(
            db, name=name, area="Adyar", capacity=capacity, occupancy=occupancy, is_open=is_open
        )
    await db.commit()

    body = (await client.get("/api/v1/public/status")).json()
    assert {c["camp"]: c["availability"] for c in body["camps"]} == {
        "Roomy": "space_available",
        "Almost": "nearly_full",
        "Packed": "full",
        "Over": "full",
        "Shut": "closed",
    }
    assert set(body["camps"][0]) == {"camp", "area", "availability"}
    assert (body["totals"]["camps_open"], body["totals"]["camps_with_space"]) == (4, 2)


async def test_it_needs_no_login_and_can_be_cached_briefly(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/public/status")
    assert response.status_code == 200
    assert "max-age" in response.headers["cache-control"]
    assert uuid.UUID(int=0).hex not in response.text
