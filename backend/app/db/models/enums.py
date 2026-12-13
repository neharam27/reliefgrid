"""Enumerations stored as Postgres enum types."""

from enum import StrEnum

from sqlalchemy import Enum


class UserRole(StrEnum):
    VOLUNTEER = "volunteer"
    COORDINATOR = "coordinator"
    CAMP_MANAGER = "camp_manager"
    ADMIN = "admin"


class IntakeChannel(StrEnum):
    WEB_FORM = "web_form"
    WHATSAPP = "whatsapp"
    SMS = "sms"


class ProcessingStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    PROCESSED = "processed"
    FAILED = "failed"


class UrgencyLevel(StrEnum):
    """Declared low to critical, so `ORDER BY urgency DESC` puts critical first."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class RequestStatus(StrEnum):
    NEEDS_REVIEW = "needs_review"
    OPEN = "open"
    CLAIMED = "claimed"
    EN_ROUTE = "en_route"
    ON_SITE = "on_site"
    RESOLVED = "resolved"
    UNREACHABLE = "unreachable"
    REJECTED = "rejected"
    MERGED = "merged"


def pg_enum(enum_class: type[StrEnum], name: str) -> Enum:
    return Enum(enum_class, name=name, values_callable=lambda e: [member.value for member in e])


USER_ROLE = pg_enum(UserRole, "user_role")
INTAKE_CHANNEL = pg_enum(IntakeChannel, "intake_channel")
PROCESSING_STATUS = pg_enum(ProcessingStatus, "processing_status")
URGENCY_LEVEL = pg_enum(UrgencyLevel, "urgency_level")
REQUEST_STATUS = pg_enum(RequestStatus, "request_status")
