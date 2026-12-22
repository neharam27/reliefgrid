from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, Request, Response

from app.auth import service
from app.auth.jwt import create_access_token
from app.auth.rbac import require_authenticated
from app.auth.schemas import (
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
    UserOut,
)
from app.config import Settings
from app.db.models import User
from app.dependencies import ResourcesDep, SessionDep
from app.errors import UnauthorizedError
from app.ratelimit import client_address, limit_login

router = APIRouter(prefix="/auth", tags=["auth"])

REFRESH_COOKIE = "rg_refresh"
_COOKIE_PATH = "/api/v1/auth"

RefreshCookie = Annotated[str | None, Cookie(alias=REFRESH_COOKIE)]


def _token_response(
    response: Response,
    settings: Settings,
    user: User,
    refresh_token: str,
    *,
    expose_refresh_token: bool = True,
) -> TokenResponse:
    response.set_cookie(
        REFRESH_COOKIE,
        refresh_token,
        max_age=settings.refresh_token_ttl_days * 24 * 3600,
        path=_COOKIE_PATH,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
    )
    response.headers["Cache-Control"] = "no-store"
    return TokenResponse(
        access_token=create_access_token(user.id, settings),
        expires_in=settings.access_token_ttl_minutes * 60,
        refresh_token=refresh_token if expose_refresh_token else None,
        user=UserOut.model_validate(user),
    )


@router.post("/register", status_code=201, summary="Volunteer sign-up")
async def register(
    body: RegisterRequest, response: Response, session: SessionDep, resources: ResourcesDep
) -> TokenResponse:
    settings = resources.settings
    user = await service.register_volunteer(session, settings, body)
    refresh_token = await service.issue_refresh_token(session, settings, user.id)
    return _token_response(response, settings, user, refresh_token)


@router.post("/login", summary="Log in with a phone number or email")
async def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    session: SessionDep,
    resources: ResourcesDep,
) -> TokenResponse:
    settings = resources.settings
    # Counted before the password is checked, which also bounds the cost of hashing.
    account = service.login_identity(body.login)
    await limit_login(
        resources.redis, settings, client_address(request, settings.client_address_header), account
    )
    user = await service.authenticate(session, settings, body.login, body.password)
    refresh_token = await service.issue_refresh_token(session, settings, user.id)
    return _token_response(response, settings, user, refresh_token)


@router.post("/refresh", summary="Swap a refresh token for new tokens")
async def refresh(
    response: Response,
    session: SessionDep,
    resources: ResourcesDep,
    body: RefreshRequest | None = None,
    cookie: RefreshCookie = None,
) -> TokenResponse:
    from_body = body.refresh_token if body else None
    token = from_body or cookie
    if not token:
        raise UnauthorizedError("No refresh token was sent.")
    settings = resources.settings
    user, replacement = await service.rotate_refresh_token(session, settings, token)
    # A cookie caller is a browser: never hand the long-lived token to page scripts.
    return _token_response(
        response, settings, user, replacement, expose_refresh_token=bool(from_body)
    )


@router.post("/logout", status_code=204, summary="Revoke this login's refresh tokens")
async def logout(
    response: Response,
    session: SessionDep,
    body: RefreshRequest | None = None,
    cookie: RefreshCookie = None,
) -> None:
    token = (body.refresh_token if body else None) or cookie
    if token:
        await service.revoke_refresh_token(session, token)
    response.delete_cookie(REFRESH_COOKIE, path=_COOKIE_PATH)


@router.get("/me", summary="The current user")
async def me(user: Annotated[User, Depends(require_authenticated)]) -> UserOut:
    return UserOut.model_validate(user)
