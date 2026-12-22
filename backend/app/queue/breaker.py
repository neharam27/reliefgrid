"""A circuit breaker for the queue, so that a dead queue costs one slow request, not every one.

Intake stores a report before it enqueues it, so skipping the enqueue loses nothing: the sweeper
puts any message that never reached the queue back. What the breaker saves is the wait. With the
queue down, each report used to spend the whole connection timeout trying (2 s), and under load that
holds requests open until the server has none left.

Closed: calls go through. After `threshold` failures in a row it opens, and for `cooldown`
seconds calls are refused at once. Then one call is let through as a trial: if it works the
breaker closes, if it fails the breaker opens for another cooldown.
"""

import time
from collections.abc import Callable


class CircuitBreaker:
    def __init__(
        self,
        threshold: int = 3,
        cooldown: float = 10.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._threshold = threshold
        self._cooldown = cooldown
        self._clock = clock
        self._failures = 0
        self._opened_at: float | None = None
        self._trial = False

    @property
    def is_open(self) -> bool:
        return self._opened_at is not None

    def allow(self) -> bool:
        """True if the caller may try. Exactly one caller gets the trial once the cooldown ends."""
        if self._opened_at is None:
            return True
        if self._trial or self._clock() - self._opened_at < self._cooldown:
            return False
        self._trial = True
        return True

    def succeeded(self) -> None:
        self._failures = 0
        self._opened_at = None
        self._trial = False

    def failed(self) -> None:
        self._failures += 1
        if self._trial or self._failures >= self._threshold:
            self._opened_at = self._clock()
        self._trial = False
