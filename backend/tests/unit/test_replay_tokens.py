"""The replay's cache of access tokens."""

import time
import uuid

import jwt
import pytest

from app.config import Settings
from app.demo.replay.control import Tokens


def test_a_token_is_replaced_once_the_clock_says_it_is_old(monkeypatch: pytest.MonkeyPatch) -> None:
    """A laptop that sleeps in the middle of a replay must not go on using expired tokens."""
    settings = Settings(_env_file=None)
    tokens = Tokens(settings)
    user = uuid.uuid4()
    first = tokens(user)
    assert tokens(user) == first  # reused while fresh

    real = time.time()
    monkeypatch.setattr(time, "time", lambda: real + 2 * 3600)  # two hours asleep
    second = tokens(user)
    assert second != first
    claims = jwt.decode(second, options={"verify_signature": False})
    assert claims["sub"] == str(user)
