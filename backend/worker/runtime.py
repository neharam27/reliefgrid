"""Shared start-up and shutdown for the long-running processes."""

import asyncio
import contextlib
import signal
from collections.abc import Awaitable, Callable

import structlog
from prometheus_client import start_http_server

from app.config import get_settings
from app.logging import configure_logging
from app.resources import Resources

log = structlog.get_logger(__name__)


async def pause(stop: asyncio.Event, seconds: float) -> None:
    """Sleeps, but wakes at once when asked to stop."""
    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(stop.wait(), seconds)


def _install_signal_handlers(stop: asyncio.Event) -> None:
    loop = asyncio.get_running_loop()
    for signum in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(signum, stop.set)
        except NotImplementedError:  # Windows
            signal.signal(signum, lambda *_: loop.call_soon_threadsafe(stop.set))


async def _serve(name: str, main: Callable[[Resources, asyncio.Event], Awaitable[None]]) -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    stop = asyncio.Event()
    _install_signal_handlers(stop)
    start_http_server(settings.worker_metrics_port)
    resources = Resources.create(settings)
    log.info(f"{name}.started")
    try:
        await main(resources, stop)
    finally:
        await resources.close()
        log.info(f"{name}.stopped")


def run_service(name: str, main: Callable[[Resources, asyncio.Event], Awaitable[None]]) -> None:
    asyncio.run(_serve(name, main))
