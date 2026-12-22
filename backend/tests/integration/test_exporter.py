"""The queue-depth exporter that Prometheus reads."""

import asyncio
import uuid

import pytest
from fastapi import FastAPI
from prometheus_client import REGISTRY

from app.resources import Resources
from worker import exporter
from worker.runtime import pause


@pytest.fixture
def resources(app: FastAPI, clean_state: None) -> Resources:
    found: Resources = app.state.resources
    return found


def _depth(queue: str, state: str) -> float | None:
    return REGISTRY.get_sample_value("sqs_queue_messages", {"queue": queue, "state": state})


async def test_depths_are_published_for_the_queue_and_its_dead_letter_queue(
    resources: Resources,
) -> None:
    for _ in range(3):
        await resources.queue.send(uuid.uuid4(), None)

    await exporter.read_depths(resources)

    # The queue's own counts are approximate, so compare with what it reports now.
    settings = resources.settings
    visible, in_flight = await resources.queue.depth()
    assert visible >= 1
    assert _depth(settings.queue_name, "visible") == visible
    assert _depth(settings.queue_name, "in_flight") == in_flight
    assert _depth(settings.dlq_name, "visible") == 0


async def test_the_exporter_publishes_nothing_rather_than_stale_figures_when_the_queue_fails(
    resources: Resources, monkeypatch: pytest.MonkeyPatch
) -> None:
    await exporter.read_depths(resources)
    assert _depth(resources.settings.queue_name, "visible") is not None

    async def broken(*_: object, **__: object) -> tuple[int, int]:
        raise ConnectionError("queue is down")

    monkeypatch.setattr(resources.queue, "depth", broken)
    stop = asyncio.Event()
    task = asyncio.create_task(exporter._main(resources, stop))
    await asyncio.sleep(0.2)
    stop.set()
    await task

    assert _depth(resources.settings.queue_name, "visible") is None


async def test_pause_returns_at_once_when_asked_to_stop() -> None:
    stop = asyncio.Event()
    stop.set()
    await asyncio.wait_for(pause(stop, 30), timeout=1)
