"""SQS access (ElasticMQ locally). Messages carry only an id; the data lives in Postgres."""

import asyncio
import uuid
from dataclasses import dataclass
from typing import Any

import aioboto3
from botocore.config import Config

from app.config import Settings
from app.queue.breaker import CircuitBreaker

_TRACE_ATTRIBUTE = "trace_id"


@dataclass(frozen=True)
class QueueMessage:
    message_id: uuid.UUID | None  # None when the body is not one of our ids
    trace_id: str | None
    receipt_handle: str
    receive_count: int


class SQSQueue:
    """One client is opened on first use and reused until `close`."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._session = aioboto3.Session()
        self._context: Any = None
        self._client: Any = None
        self._urls: dict[str, str] = {}
        self._lock = asyncio.Lock()
        # Used by intake, which can skip the enqueue because the sweeper makes up for it.
        self.enqueue_breaker = CircuitBreaker()

    async def _connected(self) -> Any:
        async with self._lock:
            if self._client is None:
                settings = self._settings
                secret = settings.aws_secret_access_key
                self._context = self._session.client(
                    "sqs",
                    endpoint_url=settings.queue_endpoint_url or None,
                    region_name=settings.aws_region,
                    aws_access_key_id=settings.aws_access_key_id,
                    aws_secret_access_key=secret.get_secret_value() if secret else None,
                    config=Config(
                        connect_timeout=2,
                        read_timeout=25,  # longer than the 20 s long poll
                        retries={"max_attempts": 2},
                        max_pool_connections=50,
                    ),
                )
                self._client = await self._context.__aenter__()
        return self._client

    async def _url(self, name: str) -> str:
        if name not in self._urls:
            client = await self._connected()
            # The URL format differs between ElasticMQ and AWS, so always ask.
            self._urls[name] = (await client.get_queue_url(QueueName=name))["QueueUrl"]
        return self._urls[name]

    async def send(self, message_id: uuid.UUID, trace_id: str | None) -> None:
        client = await self._connected()
        attributes = (
            {_TRACE_ATTRIBUTE: {"DataType": "String", "StringValue": trace_id}} if trace_id else {}
        )
        await client.send_message(
            QueueUrl=await self._url(self._settings.queue_name),
            MessageBody=str(message_id),
            MessageAttributes=attributes,
        )

    async def receive(
        self, max_messages: int = 10, wait_seconds: int = 20, *, dead_letters: bool = False
    ) -> list[QueueMessage]:
        client = await self._connected()
        name = self._settings.dlq_name if dead_letters else self._settings.queue_name
        response = await client.receive_message(
            QueueUrl=await self._url(name),
            MaxNumberOfMessages=max(1, min(max_messages, 10)),
            WaitTimeSeconds=wait_seconds,
            MessageAttributeNames=[_TRACE_ATTRIBUTE],
            AttributeNames=["ApproximateReceiveCount"],
        )
        return [_parse(raw) for raw in response.get("Messages", [])]

    async def delete(self, receipt_handle: str, *, dead_letters: bool = False) -> None:
        client = await self._connected()
        name = self._settings.dlq_name if dead_letters else self._settings.queue_name
        await client.delete_message(QueueUrl=await self._url(name), ReceiptHandle=receipt_handle)

    async def change_visibility(self, receipt_handle: str, seconds: int) -> None:
        client = await self._connected()
        await client.change_message_visibility(
            QueueUrl=await self._url(self._settings.queue_name),
            ReceiptHandle=receipt_handle,
            VisibilityTimeout=seconds,
        )

    async def depth(self, *, dead_letters: bool = False) -> tuple[int, int]:
        """Messages waiting, and messages a consumer is working on. Both are approximate."""
        client = await self._connected()
        name = self._settings.dlq_name if dead_letters else self._settings.queue_name
        response = await client.get_queue_attributes(
            QueueUrl=await self._url(name),
            AttributeNames=[
                "ApproximateNumberOfMessages",
                "ApproximateNumberOfMessagesNotVisible",
            ],
        )
        attributes = response["Attributes"]
        return (
            int(attributes["ApproximateNumberOfMessages"]),
            int(attributes["ApproximateNumberOfMessagesNotVisible"]),
        )

    async def purge(self, *, dead_letters: bool = False) -> None:
        """Deletes everything in a queue. Used by tests and demo resets."""
        client = await self._connected()
        name = self._settings.dlq_name if dead_letters else self._settings.queue_name
        await client.purge_queue(QueueUrl=await self._url(name))

    async def ping(self) -> None:
        client = await self._connected()
        await client.get_queue_url(QueueName=self._settings.queue_name)

    async def close(self) -> None:
        if self._context is not None:
            await self._context.__aexit__(None, None, None)
            self._context = self._client = None


def _parse(raw: dict[str, Any]) -> QueueMessage:
    try:
        message_id: uuid.UUID | None = uuid.UUID(raw["Body"])
    except ValueError:
        message_id = None
    attribute = raw.get("MessageAttributes", {}).get(_TRACE_ATTRIBUTE, {})
    return QueueMessage(
        message_id=message_id,
        trace_id=attribute.get("StringValue"),
        receipt_handle=raw["ReceiptHandle"],
        receive_count=int(raw.get("Attributes", {}).get("ApproximateReceiveCount", 1)),
    )
