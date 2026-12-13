"""A fixed-window limiter in Redis."""

import time

import structlog
from fastapi import Request
from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.dependencies import ResourcesDep
from app.errors import RateLimitedError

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
            "Too many messages. Please wait and try again.",
            headers={"Retry-After": str(retry_after)},
        )


async def limit_form_by_ip(request: Request, resources: ResourcesDep) -> None:
    # Behind a proxy, uvicorn must be told to trust it (FORWARDED_ALLOW_IPS) or every
    # visitor shares the proxy's address.
    address = request.client.host if request.client else "unknown"
    await enforce(resources.redis, f"form:{address}", resources.settings.rate_limit_form_per_minute)
