"""Liveness, readiness and metrics endpoints."""

import asyncio
from collections.abc import Awaitable

import structlog
from fastapi import APIRouter, Response
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy import text

from app.dependencies import ResourcesDep
from app.errors import problem_response
from app.resources import Resources

router = APIRouter(tags=["health"])
log = structlog.get_logger(__name__)

_CHECK_TIMEOUT_SECONDS = 3.0


async def _check_database(resources: Resources) -> None:
    async with resources.engine.connect() as connection:
        await connection.execute(text("SELECT 1"))


async def _passes(name: str, check: Awaitable[object]) -> bool:
    try:
        await asyncio.wait_for(check, _CHECK_TIMEOUT_SECONDS)
    except Exception:
        # Details go to the log only; the response must not leak connection strings.
        log.warning("readiness.check_failed", check=name, exc_info=True)
        return False
    return True


@router.get("/healthz", summary="Liveness: the process is running")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/readyz", summary="Readiness: database, Redis and queue are reachable")
async def readyz(resources: ResourcesDep) -> Response:
    checks = {
        "database": _check_database(resources),
        "redis": resources.redis.ping(),
        "queue": resources.queue.ping(),
    }
    results = await asyncio.gather(*(_passes(name, check) for name, check in checks.items()))
    status = {name: "ok" if ok else "failed" for name, ok in zip(checks, results, strict=True)}
    if all(results):
        return JSONResponse({"status": "ready", "checks": status})
    return problem_response(
        503,
        "not-ready",
        "Service not ready",
        "A dependency is unreachable.",
        extra={"checks": status},
    )


@router.get("/metrics", summary="Prometheus metrics", include_in_schema=False)
async def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
