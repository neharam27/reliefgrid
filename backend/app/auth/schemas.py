import re
import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.auth.passwords import MAX_PASSWORD_BYTES
from app.db.models import UserRole

Capability = Literal["boat", "vehicle", "medical", "swimmer", "foot"]

_PHONE = re.compile(r"^\+[0-9]{10,15}$")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalise_phone(value: str) -> str:
    """Strips separators. A bare 10-digit number is taken to be Indian."""
    digits = re.sub(r"[\s\-()]", "", value)
    if len(digits) == 10 and digits.isdigit():
        digits = f"+91{digits}"
    return digits


def checked_phone(value: str) -> str:
    phone = normalise_phone(value)
    if not _PHONE.match(phone):
        raise ValueError("enter a phone number such as +91 90000 00042")
    return phone


def checked_email(value: str | None) -> str | None:
    if value is None:
        return None
    if not _EMAIL.match(value):
        raise ValueError("enter a valid email address")
    return value.lower()


class RegisterRequest(BaseModel):
    """Volunteer sign-up. Unknown fields are refused, so nobody can ask for a role."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2, max_length=100, examples=["Priya Raman"])
    phone: str = Field(max_length=25, examples=["+91 90000 00042"])
    password: str = Field(min_length=8, max_length=MAX_PASSWORD_BYTES)
    email: str | None = Field(default=None, max_length=254)
    capabilities: list[Capability] = Field(default_factory=list, max_length=5)

    @field_validator("phone")
    @classmethod
    def _valid_phone(cls, value: str) -> str:
        return checked_phone(value)

    @field_validator("password")
    @classmethod
    def _fits_bcrypt(cls, value: str) -> str:
        if len(value.encode()) > MAX_PASSWORD_BYTES:
            raise ValueError(f"password must be at most {MAX_PASSWORD_BYTES} bytes")
        return value

    @field_validator("email")
    @classmethod
    def _valid_email(cls, value: str | None) -> str | None:
        return checked_email(value)


class LoginRequest(BaseModel):
    login: str = Field(max_length=254, description="Phone number or email address")
    password: str = Field(max_length=200)


class RefreshRequest(BaseModel):
    """Browsers send nothing and use the httpOnly cookie instead."""

    refresh_token: str | None = Field(default=None, max_length=200)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    phone: str
    email: str | None
    role: UserRole
    organization_id: uuid.UUID | None


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105 - a scheme name, not a secret
    expires_in: int = Field(description="Access token lifetime in seconds")
    refresh_token: str | None = Field(
        description="Omitted when the refresh token came from the cookie"
    )
    user: UserOut
