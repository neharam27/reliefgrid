"""A fixed-window limiter in Redis."""

import hashlib
import ipaddress
import time

import structlog
from fastapi import Request
from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.config import Settings
from app.dependencies import ResourcesDep
from app.errors import RateLimitedError
from app.intake import signing

log = structlog.get_logger(__name__)

WINDOW_SECONDS = 60


async def enforce(redis: Redis, key: str, limit: int, window: int = WINDOW_SECONDS) -> None:
    """Counts one call against `key` and raises when the window's limit is passed.

    If Redis is unreachable the call is allowed: turning away a request for help is worse
    than briefly not limiting.
    """
    now = time.time()
    bucket = int(now // window)
    name = f"rl:{key}:{bucket}"
    try:
        async with redis.pipeline(transaction=True) as pipeline:
            pipeline.incr(name)
            pipeline.expire(name, window)
            count = (await pipeline.execute())[0]
    except RedisError:
        log.warning("ratelimit.unavailable", exc_info=True)
        return
    if count > limit:
        retry_after = max(1, int((bucket + 1) * window - now) + 1)
        raise RateLimitedError(
            "Too many requests. Please wait and try again.",
            headers={"Retry-After": str(retry_after)},
        )


def _viewer_host(value: str) -> str | None:
    """The address in a header such as CloudFront's `1.2.3.4:5678` or `[2001:db8::1]:5678`."""
    host = value.strip().rpartition(":")[0].strip("[]")
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        return None


def client_address(request: Request, header: str | None = None) -> str:
    """Who is calling, for the limits that are kept per address.

    Behind CloudFront every connection comes from the load balancer, so the peer address says
    nothing. `header` (CLIENT_ADDRESS_HEADER) names one that CloudFront sets to the viewer's own
    address, which a visitor cannot forge. Set it only where the load balancer accepts traffic
    from CloudFront alone; anywhere else the header is whatever the caller says it is.
    """
    if header and (host := _viewer_host(request.headers.get(header, ""))):
        return host
    return request.client.host if request.client else "unknown"


async def limit_form_by_ip(request: Request, resources: ResourcesDep) -> None:
    settings = resources.settings
    # The flood replay sends hundreds of reports from one address. In demo mode, a report
    # signed with the webhook secret comes from a trusted relay, not a stranger.
    if settings.demo_mode and signing.verify(
        await request.body(),
        request.headers.get(signing.SIGNATURE_HEADER),
        settings.webhook_secret.get_secret_value(),
    ):
        return
    await enforce(
        resources.redis,
        f"form:{client_address(request, settings.client_address_header)}",
        resources.settings.rate_limit_form_per_minute,
    )


async def limit_login(redis: Redis, settings: Settings, address: str, account: str) -> None:
    """Slows password guessing, against one account and across many.

    The per-account count is tied to the address, so that a stranger guessing at a
    coordinator's password cannot lock the coordinator out.
    """
    digest = hashlib.sha256(account.encode()).hexdigest()
    await enforce(redis, f"login:{address}:{digest}", settings.rate_limit_login_per_minute)
    await enforce(redis, f"login-ip:{address}", settings.rate_limit_login_per_address_per_minute)
