"""The queue consumer:  python -m worker.main"""

import asyncio
import time

import structlog
from sqlalchemy import select, update

from app.db.models import ProcessingStatus, RawMessage
from app.metrics import WORKER_MESSAGES, WORKER_SECONDS
from app.queue.sqs import QueueMessage
from app.resources import Resources
from worker.pipeline import FINISHED, Outcome, process_message, publish_failure
from worker.runtime import pause, run_service

_LONG_POLL_SECONDS = 20
_DLQ_POLL_SECONDS = 10
_SHUTDOWN_GRACE_SECONDS = 30
_ERROR_PAUSE_SECONDS = 2.0

log = structlog.get_logger(__name__)


def retry_delay(receive_count: int, base_seconds: int) -> int:
    return int(min(60, base_seconds * 2 ** max(0, receive_count - 1)))


class Worker:
    def __init__(self, resources: Resources) -> None:
        self.resources = resources

    async def handle(self, message: QueueMessage) -> Outcome:
        queue = self.resources.queue
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(trace_id=message.trace_id)
        begun = time.perf_counter()

        outcome = (
            Outcome.ORPHAN
            if message.message_id is None
            else await process_message(self.resources, message.message_id)
        )

        if outcome in FINISHED or outcome is Outcome.BUSY:
            # A busy message is a second copy of one somebody holds. If that worker is alive it
            # will finish; if it died, the sweeper frees the row after the processing timeout
            # and enqueues it again. Left on the queue, the copy came back every minute, and
            # after five tries went to the dead-letter queue although nothing was wrong (found
            # by killing a worker under load, docs/results.md).
            await queue.delete(message.receipt_handle)
        else:
            # Not deleted: SQS redelivers, and after enough tries moves it to the DLQ.
            delay = retry_delay(
                message.receive_count, self.resources.settings.worker_retry_delay_seconds
            )
            await queue.change_visibility(message.receipt_handle, delay)

        WORKER_MESSAGES.labels(outcome.value).inc()
        WORKER_SECONDS.observe(time.perf_counter() - begun)
        return outcome

    async def _handle_safely(self, message: QueueMessage) -> None:
        try:
            await self.handle(message)
        except Exception:
            # The message stays on the queue and comes back after its visibility timeout.
            log.exception("worker.handle_failed")

    async def run_once(self, wait_seconds: int = 1) -> list[Outcome]:
        """One batch, processed concurrently."""
        messages = await self.resources.queue.receive(10, wait_seconds)
        return list(await asyncio.gather(*(self.handle(message) for message in messages)))

    async def handle_dead_letters(self, wait_seconds: int = 1) -> int:
        """Marks messages SQS gave up on, so that a person sees them."""
        queue = self.resources.queue
        messages = await queue.receive(10, wait_seconds, dead_letters=True)
        for message in messages:
            if message.message_id is not None:
                await self._give_up(message)
            await queue.delete(message.receipt_handle, dead_letters=True)
        return len(messages)

    async def _give_up(self, message: QueueMessage) -> None:
        """Only messages out of attempts become `failed`.

        Anything else (say the database was down on every delivery) stays pending, and the
        sweeper puts it back on the queue.
        """
        async with self.resources.sessions() as session:
            marked = await session.scalar(
                update(RawMessage)
                .where(
                    RawMessage.id == message.message_id,
                    RawMessage.processing_status != ProcessingStatus.PROCESSED,
                    RawMessage.attempts >= self.resources.settings.max_attempts,
                )
                .values(processing_status=ProcessingStatus.FAILED)
                .returning(RawMessage.id)
            )
            await session.commit()
            if marked is None:
                status = await session.scalar(
                    select(RawMessage.processing_status).where(RawMessage.id == message.message_id)
                )
                log.warning("worker.dead_letter_left", status=status)
                return
        log.error("worker.message_failed", raw_message_id=str(marked))
        await publish_failure(self.resources, marked, message.trace_id)

    async def _consume(self, stop: asyncio.Event) -> None:
        running: set[asyncio.Task[None]] = set()
        stopping = asyncio.create_task(stop.wait())
        concurrency = self.resources.settings.worker_concurrency
        try:
            while not stop.is_set():
                if len(running) >= concurrency:
                    await asyncio.wait({*running, stopping}, return_when=asyncio.FIRST_COMPLETED)
                    continue
                poll = asyncio.create_task(
                    self.resources.queue.receive(concurrency - len(running), _LONG_POLL_SECONDS)
                )
                done, _ = await asyncio.wait({poll, stopping}, return_when=asyncio.FIRST_COMPLETED)
                if poll not in done:
                    poll.cancel()
                    break
                try:
                    messages = poll.result()
                except Exception:
                    log.warning("worker.receive_failed", exc_info=True)
                    await pause(stop, _ERROR_PAUSE_SECONDS)
                    continue
                for message in messages:
                    task = asyncio.create_task(self._handle_safely(message))
                    running.add(task)
                    task.add_done_callback(running.discard)
        finally:
            stopping.cancel()
            if running:
                log.info("worker.draining", in_flight=len(running))
                await asyncio.wait(running, timeout=_SHUTDOWN_GRACE_SECONDS)

    async def _watch_dead_letters(self, stop: asyncio.Event) -> None:
        while not stop.is_set():
            try:
                await self.handle_dead_letters(_DLQ_POLL_SECONDS)
            except Exception:
                log.warning("worker.dead_letter_poll_failed", exc_info=True)
                await pause(stop, _ERROR_PAUSE_SECONDS)

    async def run(self, stop: asyncio.Event) -> None:
        """Consumes until `stop` is set, then finishes what is in flight."""
        watcher = asyncio.create_task(self._watch_dead_letters(stop))
        try:
            await self._consume(stop)
        finally:
            watcher.cancel()
            await asyncio.gather(watcher, return_exceptions=True)


async def _main(resources: Resources, stop: asyncio.Event) -> None:
    await Worker(resources).run(stop)


if __name__ == "__main__":
    run_service("worker", _main)
