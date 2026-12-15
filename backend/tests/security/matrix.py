"""Reads every route's declared roles from the app and checks that they are enforced."""

import re
import uuid
from collections.abc import Iterator
from dataclasses import dataclass

import httpx
from fastapi import FastAPI
from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute, APIWebSocketRoute, iter_route_contexts

from app.auth.rbac import ROLES_ATTRIBUTE
from app.db.models import UserRole
from tests.conftest import RoleHeaders

# FastAPI's own documentation pages.
DOCUMENTATION_PATHS = {"/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"}
# These check the token themselves. tests/integration/test_websocket.py proves they do.
SELF_AUTHENTICATING_SOCKETS = {"/api/v1/ws"}


@dataclass(frozen=True)
class RouteAccess:
    method: str
    path: str
    allowed: frozenset[UserRole] | None  # None: no role guard at all


def _declared_roles(dependant: Dependant) -> Iterator[frozenset[UserRole]]:
    for dependency in dependant.dependencies:
        roles = getattr(dependency.call, ROLES_ATTRIBUTE, None)
        if roles is not None:
            yield roles
        yield from _declared_roles(dependency)


def inspect_routes(app: FastAPI) -> list[RouteAccess]:
    found: list[RouteAccess] = []
    for context in iter_route_contexts(app.routes):
        if context.path in DOCUMENTATION_PATHS:
            continue
        socket = isinstance(context.original_route, APIWebSocketRoute)
        if socket and context.path in SELF_AUTHENTICATING_SOCKETS:
            continue
        if not isinstance(context.original_route, APIRoute):
            # WebSockets and mounts need their own rule before they can be added.
            raise AssertionError(f"route type not covered by the access matrix: {context.path}")
        guards = list(_declared_roles(context.dependant))
        # Several guards all have to pass, so the effective set is their intersection.
        allowed = frozenset.intersection(*guards) if guards else None
        assert context.path is not None
        found.extend(
            RouteAccess(method, context.path, allowed) for method in sorted(context.methods or ())
        )
    return found


async def matrix_violations(
    app: FastAPI, client: httpx.AsyncClient, as_role: RoleHeaders
) -> list[str]:
    """Calls every guarded route anonymously and as every role."""
    headers = {role: await as_role(role) for role in UserRole}
    violations: list[str] = []
    for route in inspect_routes(app):
        if route.allowed is None:
            continue
        url = re.sub(r"\{[^}]+\}", str(uuid.uuid4()), route.path)
        label = f"{route.method} {route.path}"

        anonymous = await client.request(route.method, url)
        if anonymous.status_code != 401:
            violations.append(f"{label}: anonymous got {anonymous.status_code}, expected 401")
        for role in UserRole:
            status = (await client.request(route.method, url, headers=headers[role])).status_code
            if role in route.allowed and status in (401, 403):
                violations.append(f"{label}: {role.value} is allowed but got {status}")
            if role not in route.allowed and status != 403:
                violations.append(f"{label}: {role.value} got {status}, expected 403")
    return violations
