"""Characters the database cannot store must never cause a server error or lose a report."""

import json
from typing import Any

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db.models import RawMessage, UserRole
from app.intake import signing
from tests import factories
from tests.conftest import RoleHeaders

NUL = "\x00"
HALF_EMOJI = "\ud83d"  # what is left when a gateway cuts a message in the middle of an emoji


def _raw_json(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload).encode()  # ASCII, so both characters travel as \u escapes


@pytest.mark.parametrize("bad", [NUL, HALF_EMOJI])
async def test_form_report_is_kept_without_the_unstorable_character(
    client: httpx.AsyncClient, db: AsyncSession, bad: str
) -> None:
    report = {
        "phone": "+919000000042",
        "name": f"Pri{bad}ya",
        "description": f"Water inside{bad} the house",
        "location_text": f"Velachery{bad}",
    }
    response = await client.post(
        "/api/v1/intake/form",
        content=_raw_json(report),
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 202, response.text
    stored = await db.scalar(select(RawMessage))
    assert stored is not None
    assert stored.body == "Water inside the house"
    assert stored.form_payload is not None
    assert (stored.form_payload["name"], stored.form_payload["location_text"]) == (
        "Priya",
        "Velachery",
    )


@pytest.mark.parametrize("bad", [NUL, HALF_EMOJI])
async def test_webhook_message_is_kept_without_the_unstorable_character(
    client: httpx.AsyncClient, db: AsyncSession, settings: Settings, bad: str
) -> None:
    body = _raw_json({"from": "+919000000042", "body": f"help{bad} venum", "message_id": "x1"})
    signature = signing.sign(body, settings.webhook_secret.get_secret_value())
    response = await client.post(
        "/api/v1/intake/webhook/sms",
        content=body,
        headers={signing.SIGNATURE_HEADER: signature},
    )
    assert response.status_code == 202, response.text
    stored = await db.scalar(select(RawMessage))
    assert stored is not None
    assert stored.body == "help venum"


async def test_report_made_only_of_unstorable_characters_is_refused(
    client: httpx.AsyncClient,
) -> None:
    response = await client.post(
        "/api/v1/intake/form", json={"phone": "+919000000042", "description": NUL * 10}
    )
    assert response.status_code == 422


@pytest.mark.parametrize(
    ("method", "url", "kwargs"),
    [
        ("POST", "/api/v1/auth/login", {"json": {"login": f"a{NUL}@demo", "password": "x"}}),
        (
            "POST",
            "/api/v1/auth/register",
            {
                "json": {
                    "name": f"A{NUL}run",
                    "phone": "+919000000077",
                    "password": "a-long-password",
                }
            },
        ),
        ("GET", "/api/v1/requests", {"params": {"q": f"a{NUL}"}}),
        ("GET", "/api/v1/requests", {"params": {"area": f"a{NUL}"}}),
    ],
)
async def test_unstorable_character_elsewhere_is_a_client_error(
    client: httpx.AsyncClient,
    as_role: RoleHeaders,
    method: str,
    url: str,
    kwargs: dict[str, Any],
) -> None:
    headers = await as_role(UserRole.COORDINATOR)
    response = await client.request(method, url, headers=headers, **kwargs)
    assert response.status_code == 422, response.text
    assert response.json()["type"] == "invalid-characters"


@pytest.mark.parametrize(
    "credentials",
    [
        {"login": f"a{HALF_EMOJI}@demo", "password": "x"},
        {"login": "a@demo", "password": HALF_EMOJI},
    ],
)
async def test_half_an_emoji_at_login_is_a_client_error(
    client: httpx.AsyncClient, credentials: dict[str, str]
) -> None:
    response = await client.post(
        "/api/v1/auth/login",
        content=_raw_json(credentials),
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 422


async def test_validation_error_naming_a_broken_key_is_still_a_client_error(
    client: httpx.AsyncClient,
) -> None:
    response = await client.post(
        "/api/v1/intake/form",
        content=_raw_json({"phone": "+919000000042", "description": "help", HALF_EMOJI: 1}),
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 422


async def test_webhook_with_unreadable_json_is_a_validation_error(
    client: httpx.AsyncClient, settings: Settings
) -> None:
    for body in (b"not json", b"[" * 100_000):
        signature = signing.sign(body, settings.webhook_secret.get_secret_value())
        response = await client.post(
            "/api/v1/intake/webhook/sms",
            content=body,
            headers={signing.SIGNATURE_HEADER: signature},
        )
        assert response.status_code == 422


@pytest.mark.parametrize(
    ("action", "body"),
    [("patch", {"version": 1, "description": f"a{NUL}"}), ("reject", {"note": f"a{NUL}"})],
)
async def test_unstorable_character_in_a_change_leaves_the_request_alone(
    client: httpx.AsyncClient,
    db: AsyncSession,
    as_role: RoleHeaders,
    action: str,
    body: dict[str, Any],
) -> None:
    headers = await as_role(UserRole.COORDINATOR)
    request = await factories.make_request(db)
    await db.commit()
    url = f"/api/v1/requests/{request.id}"
    if action == "patch":
        response = await client.patch(url, json=body, headers=headers)
    else:
        response = await client.post(f"{url}/{action}", json=body, headers=headers)
    assert response.status_code == 422, response.text
    await db.refresh(request)
    assert (request.version, request.status.value) == (1, "open")
