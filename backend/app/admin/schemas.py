import uuid
from datetime import datetime
from typing import Annotated, Any, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.auth.passwords import MAX_PASSWORD_BYTES
from app.auth.schemas import checked_email, checked_phone
from app.db.models import UserRole

# Trimmed before the length is checked, so a name of spaces is not a name.
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)]

REPLACE_MANAGER = "Take the camp over from whoever manages it now"


class AdminUser(BaseModel):
    id: uuid.UUID
    name: str
    phone: str
    email: str | None
    role: UserRole
    is_active: bool
    organization_id: uuid.UUID | None
    organization: str | None
    camp_id: uuid.UUID | None = Field(description="The camp a camp manager looks after")
    camp: str | None
    created_at: datetime


class _UserFields(BaseModel):
    @field_validator("phone", check_fields=False)
    @classmethod
    def _phone(cls, value: str) -> str:
        return checked_phone(value)

    @field_validator("email", check_fields=False)
    @classmethod
    def _email(cls, value: str | None) -> str | None:
        return checked_email(value)

    @field_validator("password", check_fields=False)
    @classmethod
    def _password(cls, value: str | None) -> str | None:
        if value is not None and len(value.encode()) > MAX_PASSWORD_BYTES:
            raise ValueError(f"password must be at most {MAX_PASSWORD_BYTES} bytes")
        return value


class UserCreate(_UserFields):
    model_config = ConfigDict(extra="forbid")

    name: Name
    phone: str = Field(max_length=25, examples=["+91 90000 00077"])
    email: str | None = Field(default=None, max_length=254)
    password: str = Field(min_length=8, max_length=MAX_PASSWORD_BYTES)
    role: UserRole
    organization_id: uuid.UUID | None = None
    camp_id: uuid.UUID | None = Field(default=None, description="For a camp manager only")
    replace_manager: bool = Field(default=False, description=REPLACE_MANAGER)


class UserUpdate(_UserFields):
    """Send only what changes. `organization_id` and `camp_id` may be null to clear them."""

    model_config = ConfigDict(extra="forbid")

    name: Name | None = None
    role: UserRole | None = None
    is_active: bool | None = None
    organization_id: uuid.UUID | None = None
    camp_id: uuid.UUID | None = None
    replace_manager: bool = Field(default=False, description=REPLACE_MANAGER)
    password: str | None = Field(default=None, min_length=8, max_length=MAX_PASSWORD_BYTES)

    @model_validator(mode="after")
    def _something_to_change(self) -> Self:
        if not self.model_fields_set - {"replace_manager"}:
            raise ValueError("nothing to change")
        for key in ("name", "role", "is_active", "password"):
            if key in self.model_fields_set and getattr(self, key) is None:
                raise ValueError(f"{key} cannot be null")
        return self


class Organization(BaseModel):
    id: uuid.UUID
    name: str
    users: int
    created_at: datetime


class OrganizationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name


class AuditRow(BaseModel):
    id: int
    created_at: datetime
    actor_id: uuid.UUID | None
    actor: str | None = Field(description="Who did it; empty means the system")
    entity_type: str
    entity_id: uuid.UUID
    action: str
    before: dict[str, Any] | None
    after: dict[str, Any] | None
    trace_id: str | None
