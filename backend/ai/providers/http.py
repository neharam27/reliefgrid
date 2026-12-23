"""Shared plumbing for providers that call an HTTP API."""

import asyncio
import random
from collections.abc import Awaitable, Callable
from typing import Any

import httpx
import structlog
from pydantic import ValidationError

from ai.providers.base import ProviderError
from ai.schemas import Extraction

log = structlog.get_logger(__name__)

TIMEOUT_SECONDS = 20.0
MAX_RETRIES = 2  # on 429 and 5xx, after the first try
RETRYABLE = {429, 500, 502, 503, 504, 529}


async def post_with_retries(
    client: httpx.AsyncClient,
    url: str,
    *,
    headers: dict[str, str],
    body: dict[str, Any],
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    timeout: float = TIMEOUT_SECONDS,  # noqa: ASYNC109 - passed on to httpx, not an asyncio timeout
) -> dict[str, Any]:
    """POST JSON; retry rate limits and server errors with backoff; raise ProviderError."""
    for attempt in range(MAX_RETRIES + 1):
        try:
            response = await client.post(url, headers=headers, json=body, timeout=timeout)
        except httpx.TransportError as error:
            if attempt == MAX_RETRIES:
                raise ProviderError(f"network error: {type(error).__name__}") from error
        else:
            if response.status_code < 400:
                payload: dict[str, Any] = response.json()
                return payload
            if response.status_code not in RETRYABLE or attempt == MAX_RETRIES:
                # The status only: an error body can echo the request.
                raise ProviderError(f"provider answered {response.status_code}")
            log.warning("llm.retrying", status=response.status_code, attempt=attempt + 1)
        await sleep(min(8.0, 0.5 * 2**attempt) * (0.5 + random.random() / 2))  # noqa: S311
    raise ProviderError("unreachable")  # pragma: no cover


async def validated(
    ask: Callable[[str | None], Awaitable[object]], *, retries: int = 1
) -> Extraction:
    """Validate the answer; on failure ask once more, naming what was wrong."""
    complaint: str | None = None
    for attempt in range(retries + 1):
        answer = await ask(complaint)
        try:
            return Extraction.model_validate(answer)
        except ValidationError as error:
            complaint = "; ".join(
                f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors()[:5]
            )
            log.warning("llm.invalid_answer", attempt=attempt + 1)
    raise ProviderError("the provider's answer did not match the schema")
