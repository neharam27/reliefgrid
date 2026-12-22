"""Publishes queue depths for Prometheus:  python -m worker.exporter

SQS has no metrics endpoint of its own, so this reads its queue attributes.
"""

import asyncio

import structlog

from app.metrics import QUEUE_MESSAGES
from app.resources import Resources
from worker.runtime import pause, run_service

INTERVAL_SECONDS = 2.0

log = structlog.get_logger(__name__)


async def read_depths(resources: Resources) -> None:
    settings = resources.settings
    for name, dead_letters in ((settings.queue_name, False), (settings.dlq_name, True)):
        visible, in_flight = await resources.queue.depth(dead_letters=dead_letters)
        QUEUE_MESSAGES.labels(name, "visible").set(visible)
        QUEUE_MESSAGES.labels(name, "in_flight").set(in_flight)


async def _main(resources: Resources, stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            await read_depths(resources)
        except Exception:
            # Better no figure than a stale one that says all is well.
            QUEUE_MESSAGES.clear()
            log.warning("exporter.failed", exc_info=True)
        await pause(stop, INTERVAL_SECONDS)


if __name__ == "__main__":
    run_service("exporter", _main)
