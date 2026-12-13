"""RFC 7807 problem+json errors with stable `type` slugs."""

from collections.abc import Mapping
from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

PROBLEM_CONTENT_TYPE = "application/problem+json"


class AppError(Exception):
    """Base class for expected, client-facing errors."""

    status: int = 400
    slug: str = "bad-request"
    title: str = "Bad request"

    def __init__(
        self,
        detail: str | None = None,
        *,
        extra: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        super().__init__(detail or self.title)
        self.detail = detail or self.title
        self.extra = dict(extra or {})
        self.headers = dict(headers or {})


class UnauthorizedError(AppError):
    status = 401
    slug = "unauthorized"
    title = "Authentication required"

    def __init__(self, detail: str | None = None) -> None:
        super().__init__(detail, headers={"WWW-Authenticate": "Bearer"})


class ForbiddenError(AppError):
    status = 403
    slug = "forbidden"
    title = "Forbidden"


class NotFoundError(AppError):
    status = 404
    slug = "not-found"
    title = "Not found"


class ConflictError(AppError):
    status = 409
    slug = "conflict"
    title = "Conflict"


class ClaimConflictError(ConflictError):
    slug = "claim-conflict"
    title = "Already taken"


class VersionConflictError(ConflictError):
    slug = "version-conflict"
    title = "Changed by someone else"


class InvalidTransitionError(ConflictError):
    slug = "invalid-transition"
    title = "Not possible in the current status"


class InvalidSignatureError(AppError):
    status = 401
    slug = "invalid-signature"
    title = "Invalid signature"


class RateLimitedError(AppError):
    status = 429
    slug = "rate-limited"
    title = "Too many requests"


_HTTP_SLUGS = {
    401: "unauthorized",
    403: "forbidden",
    404: "not-found",
    405: "method-not-allowed",
}


def problem_response(
    status: int,
    slug: str,
    title: str,
    detail: str,
    *,
    extra: Mapping[str, Any] | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    body: dict[str, Any] = {
        "type": slug,
        "title": title,
        "status": status,
        "detail": detail,
        "trace_id": structlog.contextvars.get_contextvars().get("trace_id"),
    }
    body.update(extra or {})
    return JSONResponse(
        jsonable_encoder(body),
        status_code=status,
        headers=dict(headers or {}),
        media_type=PROBLEM_CONTENT_TYPE,
    )


async def _app_error_handler(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, AppError)  # noqa: S101 - narrows the type for mypy
    return problem_response(
        exc.status, exc.slug, exc.title, exc.detail, extra=exc.extra, headers=exc.headers
    )


async def _validation_error_handler(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)  # noqa: S101
    # Only location, message and code: echoing `input` would leak passwords and phone numbers.
    errors = [{"loc": e["loc"], "msg": e["msg"], "code": e["type"]} for e in exc.errors()]
    return problem_response(
        422,
        "validation-error",
        "Validation failed",
        "One or more fields are invalid.",
        extra={"errors": errors},
    )


async def _http_error_handler(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)  # noqa: S101
    detail = str(exc.detail)
    return problem_response(
        exc.status_code,
        _HTTP_SLUGS.get(exc.status_code, "http-error"),
        detail,
        detail,
        headers=exc.headers,
    )


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _app_error_handler)
    app.add_exception_handler(RequestValidationError, _validation_error_handler)
    app.add_exception_handler(StarletteHTTPException, _http_error_handler)
