import uuid
from datetime import datetime

from geoalchemy2 import Geography, WKBElement
from sqlalchemy import ForeignKey, Index, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, created_at, empty_text_array, uuid_pk
from app.db.geo import SRID
from app.db.models.enums import USER_ROLE, UserRole


class Organization(Base):
    __tablename__ = "organizations"

    id: Mapped[uuid.UUID] = uuid_pk()
    name: Mapped[str]
    created_at: Mapped[datetime] = created_at()


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = uuid_pk()
    organization_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("organizations.id"))
    name: Mapped[str]
    phone: Mapped[str] = mapped_column(unique=True)
    email: Mapped[str | None] = mapped_column(unique=True)
    password_hash: Mapped[str]
    role: Mapped[UserRole] = mapped_column(USER_ROLE)
    is_active: Mapped[bool] = mapped_column(default=True, server_default=text("true"))
    created_at: Mapped[datetime] = created_at()


class VolunteerProfile(Base):
    __tablename__ = "volunteer_profiles"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    capabilities: Mapped[list[str]] = empty_text_array()
    is_available: Mapped[bool] = mapped_column(default=False, server_default=text("false"))
    last_location: Mapped[WKBElement | None] = mapped_column(
        Geography("POINT", srid=SRID, spatial_index=False)
    )
    last_seen_at: Mapped[datetime | None]


class RefreshToken(Base):
    """Only the hash is stored. All tokens descending from one login share a family_id."""

    __tablename__ = "refresh_tokens"

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    token_hash: Mapped[str] = mapped_column(unique=True)
    family_id: Mapped[uuid.UUID]
    expires_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = created_at()

    __table_args__ = (
        Index(None, "user_id"),
        Index(None, "family_id"),
    )
