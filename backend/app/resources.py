"""Long-lived clients. Creating them opens no connections; the first use does."""

from dataclasses import dataclass

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.config import Settings
from app.db.session import build_engine, build_sessionmaker
from app.queue.sqs import SQSQueue


@dataclass
class Resources:
    settings: Settings
    engine: AsyncEngine
    sessions: async_sessionmaker[AsyncSession]
    redis: Redis
    queue: SQSQueue

    @classmethod
    def create(cls, settings: Settings) -> "Resources":
        engine = build_engine(
            settings.database_url, settings.db_pool_size, settings.db_max_overflow
        )
        return cls(
            settings=settings,
            engine=engine,
            sessions=build_sessionmaker(engine),
            redis=Redis.from_url(settings.redis_url),
            queue=SQSQueue(settings),
        )

    async def close(self) -> None:
        await self.queue.close()
        await self.redis.aclose()
        await self.engine.dispose()
