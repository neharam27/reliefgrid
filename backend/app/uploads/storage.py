"""Where volunteers' photos are kept: a folder locally, an S3 bucket in the cloud.

A photo lives under the id of the person who sent it, which is how reading it is checked.
Ids are UUIDs, so nothing a client sends can name a path or key outside the volunteer's own.
Which store is used is decided by one setting: UPLOAD_BUCKET (S3) or, if unset, UPLOAD_DIR.
"""

import asyncio
import uuid
from pathlib import Path
from typing import Any, Protocol

import aioboto3
from botocore.config import Config
from botocore.exceptions import ClientError

from app.config import Settings

MAX_BYTES = 400_000  # the phone aims for 300 KB
JPEG_START = b"\xff\xd8\xff"


def url_for(volunteer_id: uuid.UUID, photo_id: uuid.UUID) -> str:
    return f"/api/v1/uploads/{volunteer_id}/{photo_id}"


class PhotoStore(Protocol):
    async def save(self, volunteer_id: uuid.UUID, photo_id: uuid.UUID, data: bytes) -> None:
        """A photo is kept as first sent: sending it again changes nothing."""

    async def exists(self, volunteer_id: uuid.UUID, photo_id: uuid.UUID) -> bool: ...

    async def read(self, volunteer_id: uuid.UUID, photo_id: uuid.UUID) -> bytes | None: ...


class LocalPhotos:
    def __init__(self, directory: str) -> None:
        self._directory = directory

    def path_for(self, volunteer_id: uuid.UUID, photo_id: uuid.UUID) -> Path:
        return Path(self._directory) / str(volunteer_id) / f"{photo_id}.jpg"

    def _save(self, volunteer_id: uuid.UUID, photo_id: uuid.UUID, data: bytes) -> None:
        """Written beside the target and then renamed, so a reader never sees half a photo."""
        target = self.path_for(volunteer_id, photo_id)
        if target.is_file():
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_suffix(f".{uuid.uuid4().hex}.part")
        part.write_bytes(data)
        part.replace(target)

    async def save(self, volunteer_id: uuid.UUID, photo_id: uuid.UUID, data: bytes) -> None:
        await asyncio.to_thread(self._save, volunteer_id, photo_id, data)

    async def exists(self, volunteer_id: uuid.UUID, photo_id: uuid.UUID) -> bool:
        return await asyncio.to_thread(self.path_for(volunteer_id, photo_id).is_file)

    async def read(self, volunteer_id: uuid.UUID, photo_id: uuid.UUID) -> bytes | None:
        path = self.path_for(volunteer_id, photo_id)
        try:
            return await asyncio.to_thread(path.read_bytes)
        except FileNotFoundError:
            return None


class S3Photos:
    """One client is opened on first use and reused until `close`, like the queue's."""

    def __init__(self, settings: Settings) -> None:
        if not settings.upload_bucket:
            raise ValueError("UPLOAD_BUCKET is not set")
        self._settings = settings
        self._bucket = settings.upload_bucket
        self._session = aioboto3.Session()
        self._context: Any = None
        self._client: Any = None
        self._lock = asyncio.Lock()

    async def _connected(self) -> Any:
        async with self._lock:
            if self._client is None:
                settings = self._settings
                secret = settings.aws_secret_access_key
                self._context = self._session.client(
                    "s3",
                    endpoint_url=settings.s3_endpoint_url or None,
                    region_name=settings.aws_region,
                    aws_access_key_id=settings.aws_access_key_id,
                    aws_secret_access_key=secret.get_secret_value() if secret else None,
                    config=Config(connect_timeout=2, read_timeout=10, retries={"max_attempts": 2}),
                )
                self._client = await self._context.__aenter__()
        return self._client

    @staticmethod
    def _key(volunteer_id: uuid.UUID, photo_id: uuid.UUID) -> str:
        return f"photos/{volunteer_id}/{photo_id}.jpg"

    async def exists(self, volunteer_id: uuid.UUID, photo_id: uuid.UUID) -> bool:
        client = await self._connected()
        try:
            await client.head_object(Bucket=self._bucket, Key=self._key(volunteer_id, photo_id))
        except ClientError as problem:
            if problem.response["Error"]["Code"] in ("404", "NoSuchKey", "NotFound"):
                return False
            raise
        return True

    async def save(self, volunteer_id: uuid.UUID, photo_id: uuid.UUID, data: bytes) -> None:
        if await self.exists(volunteer_id, photo_id):
            return
        client = await self._connected()
        await client.put_object(
            Bucket=self._bucket,
            Key=self._key(volunteer_id, photo_id),
            Body=data,
            ContentType="image/jpeg",
        )

    async def read(self, volunteer_id: uuid.UUID, photo_id: uuid.UUID) -> bytes | None:
        client = await self._connected()
        try:
            found = await client.get_object(
                Bucket=self._bucket, Key=self._key(volunteer_id, photo_id)
            )
        except ClientError as problem:
            if problem.response["Error"]["Code"] in ("404", "NoSuchKey", "NotFound"):
                return None
            raise
        async with found["Body"] as body:
            data: bytes = await body.read()
        return data

    async def close(self) -> None:
        if self._context is not None:
            await self._context.__aexit__(None, None, None)
            self._context = self._client = None
