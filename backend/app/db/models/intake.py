import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Index, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, created_at, uuid_pk
from app.db.models.enums import (
    INTAKE_CHANNEL,
    PROCESSING_STATUS,
    IntakeChannel,
    ProcessingStatus,
)


class RawMessage(Base):
    """Written before any processing, so no request can be lost."""

    __tablename__ = "raw_messages"

    id: Mapped[uuid.UUID] = uuid_pk()
    channel: Mapped[IntakeChannel] = mapped_column(INTAKE_CHANNEL)
    sender_phone: Mapped[str | None]
    body: Mapped[str]
    form_payload: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    received_at: Mapped[datetime] = created_at()
    processing_status: Mapped[ProcessingStatus] = mapped_column(
        PROCESSING_STATUS, default=ProcessingStatus.PENDING, server_default=text("'pending'")
    )
    attempts: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    last_error: Mapped[str | None]
    idempotency_key: Mapped[str | None] = mapped_column(unique=True)
    tracking_code: Mapped[str] = mapped_column(unique=True)
    trace_id: Mapped[str | None]
    processing_started_at: Mapped[datetime | None]
    requeued_at: Mapped[datetime | None]  # last time the sweeper re-enqueued it (ADR-009)

    __table_args__ = (Index(None, "processing_status", "received_at"),)
