"""bcrypt hashing, run in a thread so it never blocks the event loop."""

import asyncio
from functools import lru_cache

import bcrypt

# bcrypt ignores (and recent versions reject) anything longer.
MAX_PASSWORD_BYTES = 72


def hash_password_sync(password: str, rounds: int) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds)).decode()


def _verify_sync(password: str, password_hash: str) -> bool:
    encoded = password.encode()
    if len(encoded) > MAX_PASSWORD_BYTES:
        return False
    return bcrypt.checkpw(encoded, password_hash.encode())


@lru_cache
def _dummy_hash(rounds: int) -> str:
    return hash_password_sync("no-such-account", rounds)


async def hash_password(password: str, rounds: int) -> str:
    return await asyncio.to_thread(hash_password_sync, password, rounds)


async def verify_password(password: str, password_hash: str) -> bool:
    return await asyncio.to_thread(_verify_sync, password, password_hash)


async def spend_verification_time(password: str, rounds: int) -> None:
    """Used when no account matches, so response time does not reveal which accounts exist."""
    await verify_password(password, await asyncio.to_thread(_dummy_hash, rounds))
