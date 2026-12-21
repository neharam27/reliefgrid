"""Accounts, organisations and the audit log, for administrators."""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.admin.schemas import (
    AdminUser,
    AuditRow,
    Organization,
    OrganizationIn,
    UserCreate,
    UserUpdate,
)
from app.audit import service as audit
from app.auth import passwords
from app.config import Settings
from app.db.models import (
    AuditEvent,
    RefreshToken,
    ReliefCamp,
    User,
    UserRole,
    VolunteerProfile,
)
from app.db.models import Organization as OrganizationRow
from app.errors import (
    CampHasManagerError,
    ConflictError,
    NotFoundError,
    OrganizationExistsError,
    UnprocessableError,
)

_CAMP_ROLE = UserRole.CAMP_MANAGER


def _user_query() -> Any:
    return (
        select(User, OrganizationRow.name, ReliefCamp.id, ReliefCamp.name)
        .outerjoin(OrganizationRow, OrganizationRow.id == User.organization_id)
        .outerjoin(ReliefCamp, ReliefCamp.manager_id == User.id)
    )


def _to_admin_user(row: Any) -> AdminUser:
    user, organization, camp_id, camp = row
    return AdminUser(
        id=user.id,
        name=user.name,
        phone=user.phone,
        email=user.email,
        role=user.role,
        is_active=user.is_active,
        organization_id=user.organization_id,
        organization=organization,
        camp_id=camp_id,
        camp=camp,
        created_at=user.created_at,
    )


async def list_users(
    session: AsyncSession,
    *,
    q: str | None,
    role: UserRole | None,
    is_active: bool | None,
    limit: int,
) -> list[AdminUser]:
    query = _user_query().order_by(User.created_at.desc(), User.name).limit(limit)
    if q:
        like = f"%{q.strip().replace('%', '').replace('_', ' ')}%"
        query = query.where(
            or_(User.name.ilike(like), User.phone.ilike(like), User.email.ilike(like))
        )
    if role is not None:
        query = query.where(User.role == role)
    if is_active is not None:
        query = query.where(User.is_active == is_active)
    return [_to_admin_user(row) for row in await session.execute(query)]


async def get_user(session: AsyncSession, user_id: uuid.UUID) -> AdminUser:
    row = (await session.execute(_user_query().where(User.id == user_id))).first()
    if row is None:
        raise NotFoundError("No such user.")
    return _to_admin_user(row)


async def _check_organization(session: AsyncSession, organization_id: uuid.UUID | None) -> None:
    if organization_id is not None and await session.get(OrganizationRow, organization_id) is None:
        raise UnprocessableError("No such organisation.")


async def _assign_camp(
    session: AsyncSession,
    user: User,
    camp_id: uuid.UUID | None,
    *,
    replace: bool,
    actor: User,
    trace_id: str | None,
) -> None:
    """A manager looks after one camp. Giving them a new one frees the old.

    A camp has one manager, so taking it from somebody else has to be asked for.
    """
    if camp_id is not None and user.role is not _CAMP_ROLE:
        raise UnprocessableError("Only a camp manager can be given a camp.")
    await session.execute(
        update(ReliefCamp).where(ReliefCamp.manager_id == user.id).values(manager_id=None)
    )
    if camp_id is None:
        return
    camp = await session.scalar(
        select(ReliefCamp)
        .where(ReliefCamp.id == camp_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if camp is None:
        raise UnprocessableError("No such camp.")
    previous = camp.manager_id
    if previous is not None and previous != user.id:
        name = await session.scalar(select(User.name).where(User.id == previous))
        if not replace:
            raise CampHasManagerError(
                f"{name} manages this camp. Confirm that they should be replaced.",
                extra={"manager_name": name},
            )
        audit.record(
            session,
            entity_type="user",
            entity_id=previous,
            action="replaced_as_manager",
            actor_id=actor.id,
            before={"camp_id": camp.id},
            after={"camp_id": None},
            trace_id=trace_id,
        )
    camp.manager_id = user.id


def _snapshot(user: User, camp_id: uuid.UUID | None = None) -> dict[str, Any]:
    return {
        "name": user.name,
        "role": user.role,
        "is_active": user.is_active,
        "organization_id": user.organization_id,
        "camp_id": camp_id,
    }


async def create_user(
    session: AsyncSession,
    settings: Settings,
    body: UserCreate,
    actor: User,
    trace_id: str | None,
) -> AdminUser:
    await _check_organization(session, body.organization_id)
    user = User(
        name=body.name,
        phone=body.phone,
        email=body.email,
        password_hash=await passwords.hash_password(body.password, settings.bcrypt_rounds),
        role=body.role,
        organization_id=body.organization_id,
    )
    session.add(user)
    try:
        await session.flush()
    except IntegrityError as error:
        await session.rollback()
        raise ConflictError("That phone number or email is already in use.") from error
    if body.role is UserRole.VOLUNTEER:
        session.add(VolunteerProfile(user_id=user.id, capabilities=[]))
    await _assign_camp(
        session,
        user,
        body.camp_id,
        replace=body.replace_manager,
        actor=actor,
        trace_id=trace_id,
    )
    audit.record(
        session,
        entity_type="user",
        entity_id=user.id,
        action="created",
        actor_id=actor.id,
        after=_snapshot(user, body.camp_id),
        trace_id=trace_id,
    )
    await session.commit()
    return await get_user(session, user.id)


async def update_user(
    session: AsyncSession,
    settings: Settings,
    user_id: uuid.UUID,
    body: UserUpdate,
    actor: User,
    trace_id: str | None,
) -> AdminUser:
    user = await session.scalar(
        select(User)
        .where(User.id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if user is None:
        raise NotFoundError("No such user.")
    fields = body.model_fields_set
    if user.id == actor.id and (
        ("role" in fields and body.role is not actor.role)
        or ("is_active" in fields and body.is_active is False)
    ):
        raise UnprocessableError(
            "You cannot take away your own admin access. Ask another administrator."
        )
    camp_before = await session.scalar(
        select(ReliefCamp.id).where(ReliefCamp.manager_id == user.id)
    )
    before = _snapshot(user, camp_before)

    if "organization_id" in fields:
        await _check_organization(session, body.organization_id)
        user.organization_id = body.organization_id
    if body.name is not None:
        user.name = body.name
    if body.role is not None:
        user.role = body.role
        if body.role is UserRole.VOLUNTEER and await session.get(VolunteerProfile, user.id) is None:
            session.add(VolunteerProfile(user_id=user.id, capabilities=[]))
    if body.is_active is not None:
        user.is_active = body.is_active
    if body.password is not None:
        user.password_hash = await passwords.hash_password(body.password, settings.bcrypt_rounds)

    # Somebody who stops being a camp manager no longer manages anything.
    if "camp_id" in fields or user.role is not _CAMP_ROLE:
        await _assign_camp(
            session,
            user,
            body.camp_id,
            replace=body.replace_manager,
            actor=actor,
            trace_id=trace_id,
        )

    # Signing someone out of everything when they are switched off or their password changes.
    if body.is_active is False or body.password is not None:
        await session.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=datetime.now(UTC))
        )
    camp_after = await session.scalar(select(ReliefCamp.id).where(ReliefCamp.manager_id == user.id))
    after = _snapshot(user, camp_after)
    audit.record(
        session,
        entity_type="user",
        entity_id=user.id,
        action="password_reset" if body.password is not None else "updated",
        actor_id=actor.id,
        before=before,
        after=after,
        trace_id=trace_id,
    )
    await session.commit()
    return await get_user(session, user.id)


async def list_organizations(session: AsyncSession) -> list[Organization]:
    rows = await session.execute(
        select(OrganizationRow, func.count(User.id))
        .outerjoin(User, User.organization_id == OrganizationRow.id)
        .group_by(OrganizationRow.id)
        .order_by(OrganizationRow.name)
    )
    return [
        Organization(id=org.id, name=org.name, users=count, created_at=org.created_at)
        for org, count in rows
    ]


async def _refuse_duplicate_name(
    session: AsyncSession, name: str, organization_id: uuid.UUID | None
) -> None:
    # Held until commit, so two requests cannot both find the name free.
    await session.execute(select(func.pg_advisory_xact_lock(func.hashtext(name.lower()))))
    query = select(OrganizationRow.id).where(func.lower(OrganizationRow.name) == name.lower())
    if organization_id is not None:
        query = query.where(OrganizationRow.id != organization_id)
    if await session.scalar(query.limit(1)) is not None:
        raise OrganizationExistsError("An organisation with that name already exists.")


async def save_organization(
    session: AsyncSession,
    body: OrganizationIn,
    actor: User,
    trace_id: str | None,
    organization_id: uuid.UUID | None = None,
) -> Organization:
    await _refuse_duplicate_name(session, body.name, organization_id)
    if organization_id is None:
        organization = OrganizationRow(name=body.name)
        session.add(organization)
        await session.flush()
        before: dict[str, Any] = {}
        action = "created"
    else:
        found = await session.get(OrganizationRow, organization_id)
        if found is None:
            raise NotFoundError("No such organisation.")
        organization = found
        before = {"name": organization.name}
        organization.name = body.name
        action = "renamed"
    audit.record(
        session,
        entity_type="organization",
        entity_id=organization.id,
        action=action,
        actor_id=actor.id,
        before=before,
        after={"name": organization.name},
        trace_id=trace_id,
    )
    await session.commit()
    for item in await list_organizations(session):
        if item.id == organization.id:
            return item
    raise NotFoundError("No such organisation.")


async def search_audit(
    session: AsyncSession,
    *,
    entity_type: str | None,
    entity_id: uuid.UUID | None,
    actor_id: uuid.UUID | None,
    action: str | None,
    limit: int,
) -> list[AuditRow]:
    query = (
        select(AuditEvent, User.name)
        .outerjoin(User, User.id == AuditEvent.actor_id)
        .order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
        .limit(limit)
    )
    if entity_type:
        query = query.where(AuditEvent.entity_type == entity_type)
    if entity_id:
        query = query.where(AuditEvent.entity_id == entity_id)
    if actor_id:
        query = query.where(AuditEvent.actor_id == actor_id)
    if action:
        query = query.where(AuditEvent.action == action)
    return [
        AuditRow(
            id=event.id,
            created_at=event.created_at,
            actor_id=event.actor_id,
            actor=name,
            entity_type=event.entity_type,
            entity_id=event.entity_id,
            action=event.action,
            before=event.before,
            after=event.after,
            trace_id=event.trace_id,
        )
        for event, name in await session.execute(query)
    ]
