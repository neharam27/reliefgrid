"""Administration: who may sign in and as what, organisations, and the audit log."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from app.admin import service
from app.admin.schemas import (
    AdminUser,
    AuditRow,
    Organization,
    OrganizationIn,
    UserCreate,
    UserUpdate,
)
from app.auth.rbac import require_roles
from app.db.models import User, UserRole
from app.dependencies import ResourcesDep, SessionDep

Admin = Annotated[User, Depends(require_roles(UserRole.ADMIN))]

router = APIRouter(prefix="/admin", tags=["admin"])


def _trace(request: Request) -> str | None:
    return getattr(request.state, "trace_id", None)


@router.get("/users", summary="Accounts, newest first")
async def list_users(
    user: Admin,
    session: SessionDep,
    q: Annotated[str | None, Query(max_length=100, description="Name, phone or email")] = None,
    role: UserRole | None = None,
    is_active: bool | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[AdminUser]:
    return await service.list_users(session, q=q, role=role, is_active=is_active, limit=limit)


@router.post("/users", status_code=201, summary="Create an account")
async def create_user(
    body: UserCreate,
    user: Admin,
    request: Request,
    session: SessionDep,
    resources: ResourcesDep,
) -> AdminUser:
    return await service.create_user(session, resources.settings, body, user, _trace(request))


@router.patch("/users/{user_id}", summary="Change a role, switch an account off, reset a password")
async def update_user(
    user_id: uuid.UUID,
    body: UserUpdate,
    user: Admin,
    request: Request,
    session: SessionDep,
    resources: ResourcesDep,
) -> AdminUser:
    return await service.update_user(
        session, resources.settings, user_id, body, user, _trace(request)
    )


@router.get("/organizations", summary="Organisations and how many people belong to each")
async def list_organizations(user: Admin, session: SessionDep) -> list[Organization]:
    return await service.list_organizations(session)


@router.post("/organizations", status_code=201, summary="Add an organisation")
async def create_organization(
    body: OrganizationIn, user: Admin, request: Request, session: SessionDep
) -> Organization:
    return await service.save_organization(session, body, user, _trace(request))


@router.patch("/organizations/{organization_id}", summary="Rename an organisation")
async def rename_organization(
    organization_id: uuid.UUID,
    body: OrganizationIn,
    user: Admin,
    request: Request,
    session: SessionDep,
) -> Organization:
    return await service.save_organization(session, body, user, _trace(request), organization_id)


@router.get("/audit", summary="Search the audit log")
async def audit_log(
    user: Admin,
    session: SessionDep,
    entity_type: Annotated[str | None, Query(max_length=40, examples=["camp"])] = None,
    entity_id: uuid.UUID | None = None,
    actor_id: uuid.UUID | None = None,
    action: Annotated[str | None, Query(max_length=40)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[AuditRow]:
    return await service.search_audit(
        session,
        entity_type=entity_type,
        entity_id=entity_id,
        actor_id=actor_id,
        action=action,
        limit=limit,
    )
