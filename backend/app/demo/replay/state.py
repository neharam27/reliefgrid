"""The one replay that may be running, kept in Redis so that every process sees the same."""

from redis.asyncio import Redis

from app.demo.replay.schemas import ReplayStatus

LOCK_KEY = "rg:replay:lock"
STATUS_KEY = "rg:replay:status"
STOP_KEY = "rg:replay:stop"

# The lock expires by itself if the process running the replay dies.
_LOCK_SECONDS = 30
_KEEP_SECONDS = 24 * 3600


class ReplayStore:
    def __init__(self, redis: Redis) -> None:
        self.redis = redis

    async def _holds(self, key: str, run_id: str) -> bool:
        value = await self.redis.get(key)
        return value in (run_id, run_id.encode())

    async def acquire(self, run_id: str) -> bool:
        """False if another replay is running."""
        return bool(await self.redis.set(LOCK_KEY, run_id, nx=True, ex=_LOCK_SECONDS))

    async def keep(self, run_id: str) -> None:
        if await self._holds(LOCK_KEY, run_id):
            await self.redis.expire(LOCK_KEY, _LOCK_SECONDS)

    async def release(self, run_id: str) -> None:
        if await self._holds(LOCK_KEY, run_id):
            await self.redis.delete(LOCK_KEY)

    async def save(self, status: ReplayStatus) -> None:
        await self.redis.set(STATUS_KEY, status.model_dump_json(), ex=_KEEP_SECONDS)

    async def load(self) -> ReplayStatus:
        raw = await self.redis.get(STATUS_KEY)
        if raw is None:
            return ReplayStatus()
        status = ReplayStatus.model_validate_json(raw)
        if status.state == "running" and not await self.redis.exists(LOCK_KEY):
            status.state = "stopped"  # whoever was running it has gone
        return status

    async def request_stop(self, run_id: str) -> None:
        await self.redis.set(STOP_KEY, run_id, ex=60)

    async def stop_requested(self, run_id: str) -> bool:
        return await self._holds(STOP_KEY, run_id)
