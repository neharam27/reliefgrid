"""Who is calling, and whether their role may.

Every protected route declares its roles with `require_roles` (or `require_authenticated`).
The security matrix test reads that declaration back from the route itself.
"""

from collections.abc import Callable, Coroutine
from typing import Annotated, Any

import structlog
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.auth.jwt import decode_access_token
from app.auth.service import is_usable
from app.db.models import User, UserRole
from app.dependencies import ResourcesDep, SessionDep
from app.errors import ForbiddenError, UnauthorizedError

ROLES_ATTRIBUTE = "allowed_roles"

_bearer = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    session: SessionDep,
    resources: ResourcesDep,
) -> User:
    if credentials is None:
        raise UnauthorizedError()
    user_id = decode_access_token(credentials.credentials, resources.settings)
    user = await session.get(User, user_id)
    if user is None or not is_usable(user, resources.settings):
        raise UnauthorizedError("Invalid or expired token.")
    structlog.contextvars.bind_contextvars(user_id=str(user.id))
    return user


def require_roles(*roles: UserRole) -> Callable[..., Coroutine[Any, Any, User]]:
    if not roles:
        raise ValueError("require_roles needs at least one role")
    allowed = frozenset(roles)

    async def dependency(user: Annotated[User, Depends(get_current_user)]) -> User:
        if user.role not in allowed:
            raise ForbiddenError("Your role cannot do this.")
        return user

    setattr(dependency, ROLES_ATTRIBUTE, allowed)
    return dependency


require_authenticated = require_roles(*UserRole)
