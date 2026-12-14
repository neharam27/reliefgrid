"""Accounts and refresh-token rotation with reuse detection."""

import uuid
from datetime import UTC, datetime, timedelta

import structlog
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import jwt, passwords
from app.auth.schemas import RegisterRequest, normalise_phone
from app.config import Settings
from app.db.models import RefreshToken, User, UserRole, VolunteerProfile
from app.errors import ConflictError, UnauthorizedError

log = structlog.get_logger(__name__)

# Seeded demo accounts use this suffix, which registration cannot produce.
DEMO_EMAIL_SUFFIX = "@demo"
_BAD_LOGIN = "Incorrect login or password."
_BAD_REFRESH = "Invalid or expired refresh token."


def is_usable(user: User, settings: Settings) -> bool:
    is_demo = bool(user.email and user.email.endswith(DEMO_EMAIL_SUFFIX))
    return user.is_active and (settings.demo_mode or not is_demo)


async def register_volunteer(
    session: AsyncSession, settings: Settings, data: RegisterRequest
) -> User:
    user = User(
        name=data.name,
        phone=data.phone,
        email=data.email,
        password_hash=await passwords.hash_password(data.password, settings.bcrypt_rounds),
        role=UserRole.VOLUNTEER,
    )
    session.add(user)
    try:
        await session.flush()
    except IntegrityError as error:
        await session.rollback()
        raise ConflictError("That phone number or email is already registered.") from error
    session.add(VolunteerProfile(user_id=user.id, capabilities=list(data.capabilities)))
    await session.commit()
    return user


def login_identity(login: str) -> str:
    """One spelling per account: a lower-case email or a normalised phone number."""
    login = login.strip()
    return login.lower() if "@" in login else normalise_phone(login)


async def authenticate(
    session: AsyncSession, settings: Settings, login: str, password: str
) -> User:
    identity = login_identity(login)
    condition = User.email == identity if "@" in identity else User.phone == identity
    user = await session.scalar(select(User).where(condition))
    if user is None:
        await passwords.spend_verification_time(password, settings.bcrypt_rounds)
        raise UnauthorizedError(_BAD_LOGIN)
    if not await passwords.verify_password(password, user.password_hash):
        raise UnauthorizedError(_BAD_LOGIN)
    if not is_usable(user, settings):
        raise UnauthorizedError(_BAD_LOGIN)
    return user


async def issue_refresh_token(
    session: AsyncSession,
    settings: Settings,
    user_id: uuid.UUID,
    family_id: uuid.UUID | None = None,
) -> str:
    token = jwt.new_refresh_token()
    session.add(
        RefreshToken(
            user_id=user_id,
            token_hash=jwt.hash_refresh_token(token),
            family_id=family_id or uuid.uuid4(),
            expires_at=datetime.now(UTC) + timedelta(days=settings.refresh_token_ttl_days),
        )
    )
    await session.commit()
    return token


async def _revoke_family(session: AsyncSession, family_id: uuid.UUID) -> None:
    await session.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )


async def rotate_refresh_token(
    session: AsyncSession, settings: Settings, token: str
) -> tuple[User, str]:
    """Swaps a refresh token for a new one.

    A token that was already swapped is evidence of theft, so every token from the same
    login is revoked. The row lock makes two simultaneous uses behave the same way.
    """
    row = await session.scalar(
        select(RefreshToken)
        .where(RefreshToken.token_hash == jwt.hash_refresh_token(token))
        .with_for_update()
    )
    if row is None:
        raise UnauthorizedError(_BAD_REFRESH)
    if row.revoked_at is not None:
        await _revoke_family(session, row.family_id)
        await session.commit()
        log.warning("auth.refresh_token_reuse", user_id=str(row.user_id))
        raise UnauthorizedError(_BAD_REFRESH)
    if row.expires_at <= datetime.now(UTC):
        raise UnauthorizedError(_BAD_REFRESH)

    user = await session.get(User, row.user_id)
    if user is None or not is_usable(user, settings):
        await _revoke_family(session, row.family_id)
        await session.commit()
        raise UnauthorizedError(_BAD_REFRESH)

    row.revoked_at = datetime.now(UTC)
    replacement = await issue_refresh_token(session, settings, user.id, row.family_id)
    return user, replacement


async def revoke_refresh_token(session: AsyncSession, token: str) -> None:
    """Logout. Unknown tokens are ignored."""
    family_id = await session.scalar(
        select(RefreshToken.family_id).where(
            RefreshToken.token_hash == jwt.hash_refresh_token(token)
        )
    )
    if family_id is not None:
        await _revoke_family(session, family_id)
        await session.commit()
