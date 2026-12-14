"""Registration, login, token handling, rotation with reuse detection and role denial."""

import asyncio
import base64
import contextlib
import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

import httpx
import jwt
import pytest
import time_machine
from fastapi import Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.rbac import require_roles
from app.config import Settings
from app.db.models import RefreshToken, User, UserRole, VolunteerProfile
from app.main import create_app
from tests import factories
from tests.conftest import RoleHeaders

REGISTRATION = {
    "name": "Priya Raman",
    "phone": "+91 90000 00042",
    "password": "a-long-password",
    "email": "priya@example.org",
    "capabilities": ["boat"],
}


async def _register(client: httpx.AsyncClient, **changes: Any) -> httpx.Response:
    return await client.post("/api/v1/auth/register", json=REGISTRATION | changes)


async def _login(client: httpx.AsyncClient, login: str, password: str) -> httpx.Response:
    return await client.post("/api/v1/auth/login", json={"login": login, "password": password})


async def _refresh(client: httpx.AsyncClient, token: str) -> httpx.Response:
    client.cookies.clear()
    return await client.post("/api/v1/auth/refresh", json={"refresh_token": token})


async def _me(client: httpx.AsyncClient, access_token: str) -> httpx.Response:
    return await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access_token}"})


async def test_register_new_volunteer_creates_profile_and_can_call_me(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    response = await _register(client)
    assert response.status_code == 201
    body = response.json()
    assert body["user"]["role"] == "volunteer"
    assert body["user"]["phone"] == "+919000000042"

    profile = await db.scalar(select(VolunteerProfile))
    assert profile is not None
    assert profile.capabilities == ["boat"]
    user = await db.scalar(select(User))
    assert user is not None
    assert "a-long-password" not in user.password_hash

    assert (await _me(client, body["access_token"])).json()["name"] == "Priya Raman"


async def test_register_duplicate_phone_returns_conflict(client: httpx.AsyncClient) -> None:
    await _register(client)
    response = await _register(client, email="other@example.org", phone="9000000042")
    assert response.status_code == 409
    assert response.json()["type"] == "conflict"


@pytest.mark.parametrize(
    "changes",
    [
        {"role": "admin"},
        {"password": "short"},
        {"password": "p" * 73},
        {"phone": "not-a-number"},
        {"email": "admin@demo"},
        {"capabilities": ["helicopter"]},
    ],
)
async def test_register_invalid_input_is_refused(
    client: httpx.AsyncClient, changes: dict[str, Any]
) -> None:
    response = await _register(client, **changes)
    assert response.status_code == 422


@pytest.mark.parametrize("login", ["+919000000042", "9000000042", "PRIYA@example.org"])
async def test_login_phone_or_email_succeeds(client: httpx.AsyncClient, login: str) -> None:
    await _register(client)
    response = await _login(client, login, "a-long-password")
    assert response.status_code == 200


async def test_login_wrong_password_and_unknown_user_look_identical(
    client: httpx.AsyncClient,
) -> None:
    await _register(client)
    wrong = await _login(client, "+919000000042", "not-the-password")
    unknown = await _login(client, "+919999999999", "not-the-password")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["detail"] == unknown.json()["detail"]
    assert wrong.headers["WWW-Authenticate"] == "Bearer"


@contextlib.asynccontextmanager
async def _limited(
    settings: Settings, per_account: int, per_address: int
) -> AsyncIterator[httpx.AsyncClient]:
    """An app with low login limits. Fixed windows: 2 x limit + 1 calls always trip one."""
    app = create_app(
        settings.model_copy(
            update={
                "rate_limit_login_per_minute": per_account,
                "rate_limit_login_per_address_per_minute": per_address,
            }
        )
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        yield http
    await app.state.resources.close()


async def test_login_guessing_one_account_is_limited(settings: Settings, db: AsyncSession) -> None:
    async with _limited(settings, per_account=3, per_address=100) as http:
        await _register(http)
        codes = [(await _login(http, "+919000000042", "guess")).status_code for _ in range(7)]
        assert set(codes) == {401, 429}
        refused = await _login(http, "+919000000042", "a-long-password")
        assert refused.json()["type"] == "rate-limited"
        assert int(refused.headers["Retry-After"]) >= 1
        # Someone else at the same address is not locked out.
        assert (await _login(http, "other@example.org", "guess")).status_code == 401


@pytest.mark.parametrize(
    "spellings",
    [
        ["+919000000042", "9000000042", "90000 00042", "+91 90000-00042"],
        ["priya@example.org", "PRIYA@example.org", " Priya@Example.org ", "priya@EXAMPLE.org"],
    ],
)
async def test_login_limit_ignores_how_the_account_is_typed(
    settings: Settings, db: AsyncSession, spellings: list[str]
) -> None:
    async with _limited(settings, per_account=3, per_address=100) as http:
        codes = [
            (await _login(http, spellings[n % len(spellings)], "guess")).status_code
            for n in range(7)
        ]
    assert 429 in codes


async def test_login_guessing_many_accounts_from_one_address_is_limited(
    settings: Settings, db: AsyncSession
) -> None:
    async with _limited(settings, per_account=100, per_address=3) as http:
        codes = [(await _login(http, f"user{n}@demo", "guess")).status_code for n in range(7)]
    assert 429 in codes


async def test_deactivated_user_loses_login_access_and_refresh(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    tokens = (await _register(client)).json()
    user = await db.scalar(select(User))
    assert user is not None
    user.is_active = False
    await db.commit()

    assert (await _login(client, user.phone, "a-long-password")).status_code == 401
    assert (await _me(client, tokens["access_token"])).status_code == 401
    assert (await _refresh(client, tokens["refresh_token"])).status_code == 401


async def test_access_token_expired_is_refused(client: httpx.AsyncClient) -> None:
    tokens = (await _register(client)).json()
    with time_machine.travel(datetime.now(UTC) + timedelta(minutes=16), tick=False):
        assert (await _me(client, tokens["access_token"])).status_code == 401


async def test_access_token_tampered_or_unsigned_is_refused(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    token = (await _register(client)).json()["access_token"]
    victim = await factories.make_user(db, UserRole.ADMIN)
    await db.commit()

    header, payload, signature = token.split(".")
    claims = json.loads(base64.urlsafe_b64decode(payload + "=="))
    forged_claims = claims | {"sub": str(victim.id)}
    forged_payload = base64.urlsafe_b64encode(json.dumps(forged_claims).encode())
    forged = f"{header}.{forged_payload.decode().rstrip('=')}.{signature}"
    unsigned = jwt.encode(forged_claims, key="", algorithm="none")
    wrong_key = jwt.encode(forged_claims, "another-secret-of-sufficient-length-000", "HS256")

    for bad in (forged, unsigned, wrong_key, "not-a-jwt"):
        assert (await _me(client, bad)).status_code == 401


async def test_refresh_token_cannot_be_used_as_access_token(client: httpx.AsyncClient) -> None:
    tokens = (await _register(client)).json()
    assert (await _me(client, tokens["refresh_token"])).status_code == 401


async def test_refresh_rotates_and_stores_only_hashes(
    client: httpx.AsyncClient, db: AsyncSession
) -> None:
    first = (await _register(client)).json()["refresh_token"]
    response = await _refresh(client, first)
    assert response.status_code == 200
    second = response.json()["refresh_token"]
    assert second != first

    stored = (await db.scalars(select(RefreshToken.token_hash))).all()
    assert len(stored) == 2
    assert first not in stored
    assert second not in stored


async def test_refresh_reused_token_revokes_whole_family(client: httpx.AsyncClient) -> None:
    stolen = (await _register(client)).json()["refresh_token"]
    current = (await _refresh(client, stolen)).json()["refresh_token"]

    assert (await _refresh(client, stolen)).status_code == 401
    assert (await _refresh(client, current)).status_code == 401


async def test_refresh_reuse_leaves_other_logins_alone(client: httpx.AsyncClient) -> None:
    phone_login = (await _register(client)).json()["refresh_token"]
    laptop_login = (await _login(client, "+919000000042", "a-long-password")).json()
    await _refresh(client, phone_login)
    await _refresh(client, phone_login)  # reuse

    assert (await _refresh(client, laptop_login["refresh_token"])).status_code == 200


async def test_refresh_concurrent_use_of_one_token_wins_once(client: httpx.AsyncClient) -> None:
    token = (await _register(client)).json()["refresh_token"]
    client.cookies.clear()
    responses = await asyncio.gather(
        *(client.post("/api/v1/auth/refresh", json={"refresh_token": token}) for _ in range(5))
    )
    assert sorted(r.status_code for r in responses) == [200, 401, 401, 401, 401]


async def test_refresh_expired_token_is_refused(client: httpx.AsyncClient) -> None:
    token = (await _register(client)).json()["refresh_token"]
    with time_machine.travel(datetime.now(UTC) + timedelta(days=8), tick=False):
        assert (await _refresh(client, token)).status_code == 401


async def test_refresh_by_cookie_never_exposes_the_new_token(client: httpx.AsyncClient) -> None:
    registration = await _register(client)
    cookie = registration.headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=strict" in cookie
    assert "path=/api/v1/auth" in cookie

    response = await client.post("/api/v1/auth/refresh")
    assert response.status_code == 200
    assert response.json()["refresh_token"] is None
    assert response.headers["cache-control"] == "no-store"


async def test_logout_revokes_the_refresh_token(client: httpx.AsyncClient) -> None:
    token = (await _register(client)).json()["refresh_token"]
    assert (await client.post("/api/v1/auth/logout")).status_code == 204
    assert (await _refresh(client, token)).status_code == 401


async def test_demo_account_is_disabled_without_demo_mode(
    settings: Settings, db: AsyncSession
) -> None:
    await factories.make_user(db, UserRole.ADMIN, email="admin@demo")
    await db.commit()
    app = create_app(settings.model_copy(update={"demo_mode": False}))
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        response = await _login(http, "admin@demo", factories.PASSWORD)
    await app.state.resources.close()
    assert response.status_code == 401


@pytest.fixture
async def coordinator_only(
    settings: Settings, clean_state: None
) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(settings)

    @app.get("/coordinators")
    async def coordinators(
        user: Annotated[User, Depends(require_roles(UserRole.COORDINATOR))],
    ) -> None:
        return None

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        yield http
    await app.state.resources.close()


@pytest.mark.parametrize("role", list(UserRole))
async def test_require_roles_only_listed_role_passes(
    coordinator_only: httpx.AsyncClient, as_role: RoleHeaders, role: UserRole
) -> None:
    response = await coordinator_only.get("/coordinators", headers=await as_role(role))
    assert response.status_code == (200 if role is UserRole.COORDINATOR else 403)


async def test_require_roles_without_token_returns_401(
    coordinator_only: httpx.AsyncClient,
) -> None:
    response = await coordinator_only.get("/coordinators")
    assert response.status_code == 401
    assert response.json()["type"] == "unauthorized"


@pytest.mark.parametrize("body", [{"refresh_token": ""}, {"refresh_token": None}, {}])
async def test_refresh_by_cookie_with_blank_body_token_never_exposes_the_new_token(
    client: httpx.AsyncClient, body: dict[str, Any]
) -> None:
    await _register(client)
    response = await client.post("/api/v1/auth/refresh", json=body)
    assert response.status_code == 200
    assert response.json()["refresh_token"] is None
