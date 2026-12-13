"""Declarative base with predictable constraint names, so migrations can refer to them."""

import uuid
from datetime import datetime

from sqlalchemy import ARRAY, TIMESTAMP, MetaData, Text, func, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    type_annotation_map = {  # noqa: RUF012 - SQLAlchemy's declared configuration hook
        datetime: TIMESTAMP(timezone=True),
        list[str]: ARRAY(Text),
        str: Text,
    }


def uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))


def created_at() -> Mapped[datetime]:
    return mapped_column(server_default=func.now())


def updated_at() -> Mapped[datetime]:
    """Bumped by the ORM on update. Raw SQL updates must set it themselves."""
    return mapped_column(server_default=func.now(), onupdate=func.now())


def empty_text_array() -> Mapped[list[str]]:
    return mapped_column(default=list, server_default=text("'{}'"))
