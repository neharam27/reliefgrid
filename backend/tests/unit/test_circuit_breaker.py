from app.queue.breaker import CircuitBreaker


class Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def _breaker(clock: Clock) -> CircuitBreaker:
    return CircuitBreaker(threshold=3, cooldown=10, clock=clock)


def test_it_stays_closed_while_failures_are_not_in_a_row() -> None:
    breaker = _breaker(Clock())
    for _ in range(10):
        assert breaker.allow()
        breaker.failed()
        breaker.failed()
        breaker.succeeded()
    assert not breaker.is_open


def test_it_opens_after_the_threshold_and_refuses_at_once() -> None:
    breaker = _breaker(Clock())
    for _ in range(3):
        assert breaker.allow()
        breaker.failed()
    assert breaker.is_open
    assert not breaker.allow()


def test_after_the_cooldown_exactly_one_caller_gets_a_trial() -> None:
    clock = Clock()
    breaker = _breaker(clock)
    for _ in range(3):
        breaker.failed()
    clock.now += 9.9
    assert not breaker.allow()
    clock.now += 0.2
    assert breaker.allow()
    assert not breaker.allow()  # the trial is still out


def test_a_trial_that_works_closes_it() -> None:
    clock = Clock()
    breaker = _breaker(clock)
    for _ in range(3):
        breaker.failed()
    clock.now += 11
    assert breaker.allow()
    breaker.succeeded()
    assert not breaker.is_open
    assert breaker.allow() and breaker.allow()


def test_a_trial_that_fails_opens_it_for_another_cooldown() -> None:
    clock = Clock()
    breaker = _breaker(clock)
    for _ in range(3):
        breaker.failed()
    clock.now += 11
    assert breaker.allow()
    breaker.failed()
    assert breaker.is_open
    clock.now += 9
    assert not breaker.allow()
    clock.now += 2
    assert breaker.allow()
