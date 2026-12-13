"""Structured JSON logging and the per-request trace_id middleware."""

import logging
import re
import sys
import time
import uuid
from typing import Any

import structlog
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.errors import problem_response
from app.metrics import HTTP_REQUEST_SECONDS, HTTP_REQUESTS

TRACE_HEADER = "X-Trace-Id"
_VALID_TRACE_ID = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
_TOKEN_IN_URL = re.compile(r"(token=)[^&\s\"']+")

log = structlog.get_logger(__name__)


def redact_tokens(_: Any, __: str, event: structlog.types.EventDict) -> structlog.types.EventDict:
    """Strip `token=...` query values, e.g. from WebSocket connection log lines."""
    for key, value in event.items():
        if isinstance(value, str) and "token=" in value:
            event[key] = _TOKEN_IN_URL.sub(r"\1[redacted]", value)
    return event


def configure_logging(level: str) -> None:
    shared: list[structlog.types.Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.stdlib.PositionalArgumentsFormatter(),
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.format_exc_info,
        redact_tokens,
    ]
    structlog.configure(
        processors=[*shared, structlog.stdlib.ProcessorFormatter.wrap_for_formatter],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        structlog.stdlib.ProcessorFormatter(
            foreign_pre_chain=shared,
            processors=[
                structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                structlog.processors.JSONRenderer(),
            ],
        )
    )
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)
    for name in ("uvicorn", "uvicorn.error"):
        logger = logging.getLogger(name)
        logger.handlers = []
        logger.propagate = True


def _route_template(scope: Scope) -> str:
    """The matched path template, never the raw path, so metric labels stay bounded."""
    context = scope.get("fastapi", {}).get("effective_route_context")
    path = getattr(context, "path", None) or getattr(scope.get("route"), "path", None)
    return path or "unmatched"


class RequestContextMiddleware:
    """Binds a trace_id to the request, echoes it, and records one log line and metrics."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming = Headers(scope=scope).get(TRACE_HEADER, "")
        trace_id = incoming if _VALID_TRACE_ID.match(incoming) else uuid.uuid4().hex
        scope.setdefault("state", {})["trace_id"] = trace_id
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(trace_id=trace_id)

        status = 500
        started = False

        async def send_with_trace_id(message: Message) -> None:
            nonlocal status, started
            if message["type"] == "http.response.start":
                status, started = message["status"], True
                MutableHeaders(scope=message)[TRACE_HEADER] = trace_id
            await send(message)

        begun = time.perf_counter()
        try:
            await self.app(scope, receive, send_with_trace_id)
        except Exception:
            log.exception("request.unhandled_error")
            if started:
                raise
            response = problem_response(
                500, "internal-error", "Internal server error", "Something went wrong."
            )
            await response(scope, receive, send_with_trace_id)
        finally:
            elapsed = time.perf_counter() - begun
            route = _route_template(scope)
            method = scope["method"]
            HTTP_REQUESTS.labels(method, route, str(status)).inc()
            HTTP_REQUEST_SECONDS.labels(method, route).observe(elapsed)
            if route not in ("/healthz", "/readyz", "/metrics"):
                log.info(
                    "request.completed",
                    method=method,
                    path=scope["path"],
                    status=status,
                    duration_ms=round(elapsed * 1000, 1),
                )
            structlog.contextvars.clear_contextvars()
