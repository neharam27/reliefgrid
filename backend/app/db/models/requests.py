import uuid
from datetime import datetime

from geoalchemy2 import Geography, Geometry, WKBElement
from pgvector.sqlalchemy import Vector
from sqlalchemy import REAL, ForeignKey, Index, cast, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, column_property, mapped_column

from app.db.base import Base, created_at, empty_text_array, updated_at, uuid_pk
from app.db.geo import SRID
from app.db.models.enums import REQUEST_STATUS, URGENCY_LEVEL, RequestStatus, UrgencyLevel

EMBEDDING_DIMENSIONS = 384  # ADR-001


class RequestCluster(Base):
    """Duplicate reports about the same incident."""

    __tablename__ = "request_clusters"

    id: Mapped[uuid.UUID] = uuid_pk()
    created_at: Mapped[datetime] = created_at()
    # Circular with help_requests.cluster_id, so the constraint is added after both tables
    # exist and checked at commit.
    primary_request_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("help_requests.id", use_alter=True, deferrable=True, initially="DEFERRED")
    )
    member_count: Mapped[int] = mapped_column(default=1, server_default=text("1"))


class HelpRequest(Base):
    __tablename__ = "help_requests"

    id: Mapped[uuid.UUID] = uuid_pk()
    raw_message_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("raw_messages.id"), unique=True)
    cluster_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("request_clusters.id"))
    is_primary: Mapped[bool] = mapped_column(default=True, server_default=text("true"))
    location: Mapped[WKBElement | None] = mapped_column(
        Geography("POINT", srid=SRID, spatial_index=False)
    )
    location_text: Mapped[str | None]
    area: Mapped[str | None]
    geocode_confidence: Mapped[float | None] = mapped_column(REAL)
    geocode_source: Mapped[str | None]
    need_types: Mapped[list[str]] = empty_text_array()
    people_count: Mapped[int | None]
    vulnerable: Mapped[list[str]] = empty_text_array()
    water_level: Mapped[str | None]
    description: Mapped[str | None]
    summary_en: Mapped[str | None]
    contact_phone: Mapped[str | None]
    urgency: Mapped[UrgencyLevel] = mapped_column(
        URGENCY_LEVEL, default=UrgencyLevel.MEDIUM, server_default=text("'medium'")
    )
    urgency_reasons: Mapped[list[str]] = empty_text_array()
    ai_confidence: Mapped[float | None] = mapped_column(REAL)
    # Short quotes from the message that support each extracted field.
    ai_evidence: Mapped[dict[str, list[str]] | None] = mapped_column(JSONB)
    is_spam: Mapped[bool] = mapped_column(default=False, server_default=text("false"))
    review_reasons: Mapped[list[str]] = empty_text_array()
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIMENSIONS))
    # Read-only coordinates, computed by the database on load.
    lat: Mapped[float | None] = column_property(func.ST_Y(cast(location, Geometry)))
    lng: Mapped[float | None] = column_property(func.ST_X(cast(location, Geometry)))
    status: Mapped[RequestStatus] = mapped_column(
        REQUEST_STATUS,
        default=RequestStatus.NEEDS_REVIEW,
        server_default=text("'needs_review'"),
    )
    claimed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    claimed_at: Mapped[datetime | None]
    resolved_at: Mapped[datetime | None]
    version: Mapped[int] = mapped_column(default=1, server_default=text("1"))
    trace_id: Mapped[str | None]
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()

    __table_args__ = (
        Index(None, "location", postgresql_using="gist"),
        Index(None, "status", "urgency"),
        Index(
            None,
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
        Index(None, "created_at"),
        Index(None, "claimed_by", "status"),
        Index(None, "cluster_id"),
        Index(
            "ix_help_requests_active",
            "urgency",
            "created_at",
            postgresql_where=text("status IN ('open', 'needs_review')"),
        ),
    )
