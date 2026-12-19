"""Every route times every role. A new route fails here until its access is decided."""

from collections.abc import AsyncIterator
from typing import Annotated

import httpx
import pytest
from fastapi import Depends, FastAPI

from app.auth.rbac import ROLES_ATTRIBUTE, require_roles
from app.db.models import User, UserRole
from tests.conftest import RoleHeaders
from tests.security.matrix import inspect_routes, matrix_violations

# Adding to this list is a security decision: these need no login.
PUBLIC_ROUTES = {
    ("GET", "/healthz"),
    ("GET", "/readyz"),
    ("GET", "/metrics"),
    ("POST", "/api/v1/auth/register"),
    ("POST", "/api/v1/auth/login"),
    ("POST", "/api/v1/auth/refresh"),
    ("POST", "/api/v1/auth/logout"),
    # Reporters have no account. The webhooks check an HMAC signature instead.
    ("POST", "/api/v1/intake/form"),
    ("POST", "/api/v1/intake/webhook/sms"),
    ("POST", "/api/v1/intake/webhook/whatsapp"),
    ("GET", "/api/v1/intake/{tracking_id}/status"),
    # Needed before anyone signs in. No personal data.
    ("GET", "/api/v1/public/config"),
    ("GET", "/api/v1/public/places"),
    # Counts and camp availability only; tests/integration/test_public_status.py checks that.
    ("GET", "/api/v1/public/status"),
}


def test_every_route_is_either_guarded_or_listed_as_public(app: FastAPI) -> None:
    unguarded = {(r.method, r.path) for r in inspect_routes(app) if r.allowed is None}
    assert unguarded - PUBLIC_ROUTES == set(), "add require_roles, or list the route as public"
    assert PUBLIC_ROUTES - unguarded == set(), "stale entry in PUBLIC_ROUTES"


async def test_guarded_routes_enforce_their_declared_roles(
    app: FastAPI, client: httpx.AsyncClient, as_role: RoleHeaders
) -> None:
    assert await matrix_violations(app, client, as_role) == []


def _sample_app(app: FastAPI) -> FastAPI:
    """A second app sharing the real one's resources, for testing the checker itself."""
    sample = FastAPI()
    sample.state.resources = app.state.resources
    sample.exception_handlers.update(app.exception_handlers)
    return sample


async def _client(sample: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=sample)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        yield http


async def test_matrix_accepts_a_correctly_guarded_route(app: FastAPI, as_role: RoleHeaders) -> None:
    sample = _sample_app(app)

    @sample.get("/camps/{camp_id}")
    async def camp(
        camp_id: str,
        user: Annotated[User, Depends(require_roles(UserRole.CAMP_MANAGER, UserRole.ADMIN))],
    ) -> None:
        return None

    assert inspect_routes(sample)[0].allowed == frozenset({UserRole.CAMP_MANAGER, UserRole.ADMIN})
    async for http in _client(sample):
        assert await matrix_violations(sample, http, as_role) == []


async def test_matrix_catches_a_guard_that_does_not_enforce(
    app: FastAPI, as_role: RoleHeaders
) -> None:
    sample = _sample_app(app)

    async def claims_admin_only() -> None:
        return None

    setattr(claims_admin_only, ROLES_ATTRIBUTE, frozenset({UserRole.ADMIN}))

    @sample.get("/leaky", dependencies=[Depends(claims_admin_only)])
    async def leaky() -> None:
        return None

    async for http in _client(sample):
        violations = await matrix_violations(sample, http, as_role)
    assert "GET /leaky: anonymous got 200, expected 401" in violations
    assert "GET /leaky: volunteer got 200, expected 403" in violations


def test_matrix_reports_a_route_with_no_guard(app: FastAPI) -> None:
    sample = _sample_app(app)

    @sample.get("/forgotten")
    async def forgotten() -> None:
        return None

    assert [r.allowed for r in inspect_routes(sample)] == [None]


def test_matrix_refuses_route_types_it_cannot_check(app: FastAPI) -> None:
    sample = _sample_app(app)

    @sample.websocket("/ws")
    async def socket() -> None:
        return None

    with pytest.raises(AssertionError, match="not covered"):
        inspect_routes(sample)
