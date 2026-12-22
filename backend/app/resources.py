"""Long-lived clients. Creating them opens no connections; the first use does."""

from dataclasses import dataclass, field
from functools import cached_property
from typing import TYPE_CHECKING

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.config import Settings
from app.db.session import build_engine, build_sessionmaker
from app.queue.sqs import SQSQueue
from app.uploads.storage import LocalPhotos, PhotoStore, S3Photos

if TYPE_CHECKING:
    from ai.pipeline import Analyser


@dataclass
class Resources:
    settings: Settings
    engine: AsyncEngine
    sessions: async_sessionmaker[AsyncSession]
    redis: Redis
    queue: SQSQueue
    _bucket_photos: S3Photos | None = field(default=None, init=False, repr=False)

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

    @property
    def photos(self) -> PhotoStore:
        """Volunteers' photos: the bucket if one is set, else the folder."""
        if self.settings.upload_bucket:
            if self._bucket_photos is None:
                self._bucket_photos = S3Photos(self.settings)
            return self._bucket_photos
        return LocalPhotos(self.settings.upload_dir)

    @cached_property
    def analyser(self) -> "Analyser":
        """Built on first use, so processes that never read messages need no AI settings."""
        from ai.embeddings import build_embedder
        from ai.geocoding.chain import ChainGeocoder, GazetteerGeocoder
        from ai.geocoding.nominatim import NominatimGeocoder
        from ai.pipeline import Analyser
        from ai.providers import build_provider

        geocoders: list[GazetteerGeocoder | NominatimGeocoder] = [GazetteerGeocoder()]
        if self.settings.geocoder == "nominatim":
            geocoders.append(NominatimGeocoder(self.redis, self.settings.nominatim_url))
        return Analyser(
            build_provider(self.settings),
            build_embedder(self.settings),
            ChainGeocoder(*geocoders),
        )

    async def close(self) -> None:
        await self.queue.close()
        if self._bucket_photos is not None:
            await self._bucket_photos.close()
        await self.redis.aclose()
        await self.engine.dispose()
