"""SQS access (ElasticMQ locally). Send/receive arrive with the intake flow in Phase 2."""

from typing import Any

import aioboto3
from botocore.config import Config

from app.config import Settings


class SQSQueue:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._session = aioboto3.Session()

    def client(self) -> Any:
        """An async context manager yielding a botocore SQS client."""
        settings = self._settings
        secret = settings.aws_secret_access_key
        return self._session.client(
            "sqs",
            endpoint_url=settings.queue_endpoint_url,
            region_name=settings.aws_region,
            aws_access_key_id=settings.aws_access_key_id,
            aws_secret_access_key=secret.get_secret_value() if secret else None,
            config=Config(connect_timeout=2, read_timeout=25, retries={"max_attempts": 2}),
        )

    async def ping(self) -> None:
        async with self.client() as sqs:
            await sqs.get_queue_url(QueueName=self._settings.queue_name)
