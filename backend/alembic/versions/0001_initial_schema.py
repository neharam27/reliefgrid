"""initial schema

Revision ID: 0001
Revises:
"""

from typing import Any

import sqlalchemy as sa
from alembic import op
from geoalchemy2 import Geography
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | None = None
depends_on: str | None = None

ENUMS: dict[str, tuple[str, ...]] = {
    "user_role": ("volunteer", "coordinator", "camp_manager", "admin"),
    "intake_channel": ("web_form", "whatsapp", "sms"),
    "processing_status": ("pending", "processing", "processed", "failed"),
    "urgency_level": ("low", "medium", "high", "critical"),
    "request_status": (
        "needs_review",
        "open",
        "claimed",
        "en_route",
        "on_site",
        "resolved",
        "unreachable",
        "rejected",
        "merged",
    ),
}


def _enum(name: str) -> postgresql.ENUM:
    return postgresql.ENUM(*ENUMS[name], name=name, create_type=False)


def _id() -> sa.Column[Any]:
    return sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False)


def _text(name: str, *, nullable: bool = False) -> sa.Column[Any]:
    return sa.Column(name, sa.Text(), nullable=nullable)


def _text_array(name: str) -> sa.Column[Any]:
    return sa.Column(name, sa.ARRAY(sa.Text()), server_default=sa.text("'{}'"), nullable=False)


def _time(name: str, *, nullable: bool = False) -> sa.Column[Any]:
    default = None if nullable else sa.func.now()
    return sa.Column(name, sa.TIMESTAMP(timezone=True), server_default=default, nullable=nullable)


def _flag(name: str, default: bool) -> sa.Column[Any]:
    value = sa.text("true" if default else "false")
    return sa.Column(name, sa.Boolean(), server_default=value, nullable=False)


def _int(name: str, default: int) -> sa.Column[Any]:
    return sa.Column(name, sa.Integer(), server_default=sa.text(str(default)), nullable=False)


def _point(name: str, *, nullable: bool = True) -> sa.Column[Any]:
    return sa.Column(name, Geography("POINT", srid=4326, spatial_index=False), nullable=nullable)


def _fk(table: str, column: str, target: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint([column], [f"{target}.id"], name=f"fk_{table}_{column}_{target}")


def _pk(table: str, *columns: str) -> sa.PrimaryKeyConstraint:
    return sa.PrimaryKeyConstraint(*(columns or ("id",)), name=f"pk_{table}")


def _unique(table: str, column: str) -> sa.UniqueConstraint:
    return sa.UniqueConstraint(column, name=f"uq_{table}_{column}")


def upgrade() -> None:
    for extension in ("postgis", "vector", "pgcrypto"):
        op.execute(f"CREATE EXTENSION IF NOT EXISTS {extension}")
    for name, values in ENUMS.items():
        postgresql.ENUM(*values, name=name).create(op.get_bind(), checkfirst=False)

    op.create_table(
        "organizations",
        _id(),
        _text("name"),
        _time("created_at"),
        _pk("organizations"),
    )
    op.create_table(
        "users",
        _id(),
        sa.Column("organization_id", sa.Uuid()),
        _text("name"),
        _text("phone"),
        _text("email", nullable=True),
        _text("password_hash"),
        sa.Column("role", _enum("user_role"), nullable=False),
        _flag("is_active", True),
        _time("created_at"),
        _pk("users"),
        _fk("users", "organization_id", "organizations"),
        _unique("users", "phone"),
        _unique("users", "email"),
    )
    op.create_table(
        "volunteer_profiles",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        _text_array("capabilities"),
        _flag("is_available", False),
        _point("last_location"),
        _time("last_seen_at", nullable=True),
        _pk("volunteer_profiles", "user_id"),
        _fk("volunteer_profiles", "user_id", "users"),
    )
    op.create_table(
        "refresh_tokens",
        _id(),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        _text("token_hash"),
        sa.Column("family_id", sa.Uuid(), nullable=False),
        sa.Column("expires_at", sa.TIMESTAMP(timezone=True), nullable=False),
        _time("revoked_at", nullable=True),
        _time("created_at"),
        _pk("refresh_tokens"),
        _fk("refresh_tokens", "user_id", "users"),
        _unique("refresh_tokens", "token_hash"),
    )
    op.create_index("ix_refresh_tokens_user_id", "refresh_tokens", ["user_id"])
    op.create_index("ix_refresh_tokens_family_id", "refresh_tokens", ["family_id"])

    op.create_table(
        "raw_messages",
        _id(),
        sa.Column("channel", _enum("intake_channel"), nullable=False),
        _text("sender_phone", nullable=True),
        _text("body"),
        sa.Column("form_payload", postgresql.JSONB()),
        _time("received_at"),
        sa.Column(
            "processing_status",
            _enum("processing_status"),
            server_default=sa.text("'pending'"),
            nullable=False,
        ),
        _int("attempts", 0),
        _text("last_error", nullable=True),
        _text("idempotency_key", nullable=True),
        _text("tracking_code"),
        _text("trace_id", nullable=True),
        _time("processing_started_at", nullable=True),
        _pk("raw_messages"),
        _unique("raw_messages", "idempotency_key"),
        _unique("raw_messages", "tracking_code"),
    )
    op.create_index(
        "ix_raw_messages_processing_status_received_at",
        "raw_messages",
        ["processing_status", "received_at"],
    )

    op.create_table(
        "request_clusters",
        _id(),
        _time("created_at"),
        sa.Column("primary_request_id", sa.Uuid()),
        _int("member_count", 1),
        _pk("request_clusters"),
    )
    op.create_table(
        "help_requests",
        _id(),
        sa.Column("raw_message_id", sa.Uuid(), nullable=False),
        sa.Column("cluster_id", sa.Uuid()),
        _flag("is_primary", True),
        _point("location"),
        _text("location_text", nullable=True),
        _text("area", nullable=True),
        sa.Column("geocode_confidence", sa.REAL()),
        _text_array("need_types"),
        sa.Column("people_count", sa.Integer()),
        _text_array("vulnerable"),
        _text("water_level", nullable=True),
        _text("description", nullable=True),
        _text("summary_en", nullable=True),
        _text("contact_phone", nullable=True),
        sa.Column(
            "urgency", _enum("urgency_level"), server_default=sa.text("'medium'"), nullable=False
        ),
        _text_array("urgency_reasons"),
        sa.Column("ai_confidence", sa.REAL()),
        _flag("is_spam", False),
        _text_array("review_reasons"),
        sa.Column("embedding", Vector(384)),
        sa.Column(
            "status",
            _enum("request_status"),
            server_default=sa.text("'needs_review'"),
            nullable=False,
        ),
        sa.Column("claimed_by", sa.Uuid()),
        _time("claimed_at", nullable=True),
        _time("resolved_at", nullable=True),
        _int("version", 1),
        _text("trace_id", nullable=True),
        _time("created_at"),
        _time("updated_at"),
        _pk("help_requests"),
        _fk("help_requests", "raw_message_id", "raw_messages"),
        _fk("help_requests", "cluster_id", "request_clusters"),
        _fk("help_requests", "claimed_by", "users"),
        _unique("help_requests", "raw_message_id"),
    )
    op.create_foreign_key(
        "fk_request_clusters_primary_request_id_help_requests",
        "request_clusters",
        "help_requests",
        ["primary_request_id"],
        ["id"],
        deferrable=True,
        initially="DEFERRED",
    )
    op.create_index(
        "ix_help_requests_location", "help_requests", ["location"], postgresql_using="gist"
    )
    op.create_index("ix_help_requests_status_urgency", "help_requests", ["status", "urgency"])
    op.create_index(
        "ix_help_requests_embedding",
        "help_requests",
        ["embedding"],
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )
    op.create_index("ix_help_requests_created_at", "help_requests", ["created_at"])
    op.create_index("ix_help_requests_claimed_by_status", "help_requests", ["claimed_by", "status"])
    op.create_index("ix_help_requests_cluster_id", "help_requests", ["cluster_id"])
    op.create_index(
        "ix_help_requests_active",
        "help_requests",
        ["urgency", "created_at"],
        postgresql_where=sa.text("status IN ('open', 'needs_review')"),
    )

    op.create_table(
        "relief_camps",
        _id(),
        _text("name"),
        _point("location", nullable=False),
        _text("address", nullable=True),
        _text("area", nullable=True),
        sa.Column("capacity", sa.Integer(), nullable=False),
        _int("occupancy", 0),
        sa.Column("manager_id", sa.Uuid()),
        _flag("is_open", True),
        _time("updated_at"),
        _pk("relief_camps"),
        _fk("relief_camps", "manager_id", "users"),
        sa.CheckConstraint("occupancy >= 0", name="ck_relief_camps_occupancy_not_negative"),
    )
    op.create_index(
        "ix_relief_camps_location", "relief_camps", ["location"], postgresql_using="gist"
    )
    op.create_table(
        "camp_inventory",
        sa.Column("camp_id", sa.Uuid(), nullable=False),
        _text("item"),
        sa.Column("quantity", sa.Integer(), nullable=False),
        _int("low_threshold", 0),
        _time("updated_at"),
        _pk("camp_inventory", "camp_id", "item"),
        _fk("camp_inventory", "camp_id", "relief_camps"),
        sa.CheckConstraint("quantity >= 0", name="ck_camp_inventory_quantity_not_negative"),
    )

    op.create_table(
        "task_updates",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("volunteer_id", sa.Uuid(), nullable=False),
        sa.Column("new_status", _enum("request_status"), nullable=False),
        _text("note", nullable=True),
        _text("photo_url", nullable=True),
        sa.Column("client_time", sa.TIMESTAMP(timezone=True), nullable=False),
        _time("received_at"),
        _text("result", nullable=True),
        _pk("task_updates"),
        _fk("task_updates", "request_id", "help_requests"),
        _fk("task_updates", "volunteer_id", "users"),
    )
    op.create_table(
        "audit_events",
        sa.Column("id", sa.BigInteger(), nullable=False, autoincrement=True),
        sa.Column("actor_id", sa.Uuid()),
        _text("entity_type"),
        sa.Column("entity_id", sa.Uuid(), nullable=False),
        _text("action"),
        sa.Column("before", postgresql.JSONB()),
        sa.Column("after", postgresql.JSONB()),
        _text("trace_id", nullable=True),
        _time("created_at"),
        _pk("audit_events"),
        _fk("audit_events", "actor_id", "users"),
    )
    op.create_index(
        "ix_audit_events_entity_type_entity_id_created_at",
        "audit_events",
        ["entity_type", "entity_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_request_clusters_primary_request_id_help_requests",
        "request_clusters",
        type_="foreignkey",
    )
    for table in (
        "audit_events",
        "task_updates",
        "camp_inventory",
        "relief_camps",
        "help_requests",
        "request_clusters",
        "raw_messages",
        "refresh_tokens",
        "volunteer_profiles",
        "users",
        "organizations",
    ):
        op.drop_table(table)
    for name in ENUMS:
        postgresql.ENUM(name=name).drop(op.get_bind(), checkfirst=False)
    # Extensions stay: other objects in a shared database may depend on them.
