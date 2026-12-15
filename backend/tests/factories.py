"""Small builders for test data. Each one flushes so ids are available; callers commit."""

import itertools
import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.passwords import hash_password_sync
from app.db.geo import make_point
from app.db.models import (
    HelpRequest,
    IntakeChannel,
    ProcessingStatus,
    RawMessage,
    ReliefCamp,
    RequestCluster,
    RequestStatus,
    UrgencyLevel,
    User,
    UserRole,
    VolunteerProfile,
)

VELACHERY = (12.9815, 80.2180)
PASSWORD = "correct-horse-battery"
_PASSWORD_HASH = hash_password_sync(PASSWORD, rounds=4)
_sequence = itertools.count(1)


async def make_user(
    session: AsyncSession, role: UserRole = UserRole.VOLUNTEER, **overrides: Any
) -> User:
    number = next(_sequence)
    values: dict[str, Any] = {
        "name": f"Test {role.value} {number}",
        "phone": f"+9190000{number:05d}",
        "email": f"user{number}@example.org",
        "password_hash": _PASSWORD_HASH,
        "role": role,
    }
    user = User(**(values | overrides))
    session.add(user)
    await session.flush()
    return user


async def make_volunteer(
    session: AsyncSession,
    *,
    capabilities: list[str] | None = None,
    location: tuple[float, float] = VELACHERY,
    **overrides: Any,
) -> User:
    user = await make_user(session, UserRole.VOLUNTEER, **overrides)
    session.add(
        VolunteerProfile(
            user_id=user.id,
            capabilities=capabilities or [],
            is_available=True,
            last_location=make_point(*location),
        )
    )
    await session.flush()
    return user


async def make_request(
    session: AsyncSession,
    *,
    status: RequestStatus = RequestStatus.OPEN,
    urgency: UrgencyLevel = UrgencyLevel.MEDIUM,
    location: tuple[float, float] | None = VELACHERY,
    **overrides: Any,
) -> HelpRequest:
    """A help request together with the raw message it came from."""
    message = RawMessage(
        channel=IntakeChannel.WEB_FORM,
        body="Water entering the house, need food",
        processing_status=ProcessingStatus.PROCESSED,  # a request exists only after processing
        tracking_code=f"RG-T{uuid.uuid4().hex[:7].upper()}",
    )
    session.add(message)
    await session.flush()
    values: dict[str, Any] = {
        "raw_message_id": message.id,
        "status": status,
        "urgency": urgency,
        "location": make_point(*location) if location else None,
        "need_types": ["food"],
        "description": message.body,
    }
    request = HelpRequest(**(values | overrides))
    session.add(request)
    await session.flush()
    await session.refresh(request)  # loads lat and lng, which the database computes
    return request


async def make_camp(
    session: AsyncSession, *, location: tuple[float, float] = VELACHERY, **overrides: Any
) -> ReliefCamp:
    values: dict[str, Any] = {
        "name": f"Test camp {next(_sequence)}",
        "location": make_point(*location),
        "capacity": 100,
    }
    camp = ReliefCamp(**(values | overrides))
    session.add(camp)
    await session.flush()
    return camp


async def make_raw_message(session: AsyncSession, **overrides: Any) -> RawMessage:
    values: dict[str, Any] = {
        "channel": IntakeChannel.SMS,
        "body": "Velachery la thanni, help venum",
        "sender_phone": "+919000000042",
        "tracking_code": f"RG-T{uuid.uuid4().hex[:7].upper()}",
    }
    message = RawMessage(**(values | overrides))
    session.add(message)
    await session.flush()
    return message


async def make_cluster(session: AsyncSession, **overrides: Any) -> RequestCluster:
    cluster = RequestCluster(**overrides)
    session.add(cluster)
    await session.flush()
    return cluster
