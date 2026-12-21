"""Administrators manage accounts. Nobody else may, and nobody may lock themselves out."""

import uuid

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.jwt import create_access_token
from app.config import Settings
from app.db.models import AuditEvent, Organization, RefreshToken, User, UserRole
from tests import factories
from tests.conftest import RoleHeaders


@pytest.fixture
async def admin(db: AsyncSession, settings: Settings) -> tuple[User, dict[str, str]]:
    user = await factories.make_user(db, UserRole.ADMIN)
    await db.commit()
    return user, {"Authorization": f"Bearer {create_access_token(user.id, settings)}"}


def _new(**overrides: object) -> dict[str, object]:
    return {
        "name": "Lakshmi Narayanan",
        "phone": "90000 00123",
        "email": "Lakshmi@Example.org",
        "password": "a-long-password",
        "role": "coordinator",
    } | overrides


async def test_an_admin_creates_a_coordinator_who_can_sign_in(
    client: httpx.AsyncClient, admin: tuple[User, dict[str, str]]
) -> None:
    created = await client.post("/api/v1/admin/users", json=_new(), headers=admin[1])
    assert created.status_code == 201, created.text
    body = created.json()
    assert (body["phone"], body["email"], body["role"]) == (
        "+919000000123",
        "lakshmi@example.org",
        "coordinator",
    )
    assert "password" not in created.text

    login = await client.post(
        "/api/v1/auth/login", json={"login": "90000 00123", "password": "a-long-password"}
    )
    assert login.status_code == 200
    assert login.json()["user"]["role"] == "coordinator"


async def test_a_created_volunteer_can_use_the_volunteer_app(
    client: httpx.AsyncClient, admin: tuple[User, dict[str, str]]
) -> None:
    await client.post(
        "/api/v1/admin/users", json=_new(role="volunteer", email=None), headers=admin[1]
    )
    token = (
        await client.post(
            "/api/v1/auth/login", json={"login": "+919000000123", "password": "a-long-password"}
        )
    ).json()["access_token"]
    me = await client.get("/api/v1/volunteers/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200


async def test_duplicate_phone_or_email_and_bad_values_are_refused(
    client: httpx.AsyncClient, admin: tuple[User, dict[str, str]]
) -> None:
    headers = admin[1]
    assert (
        await client.post("/api/v1/admin/users", json=_new(), headers=headers)
    ).status_code == 201
    same_phone = await client.post(
        "/api/v1/admin/users", json=_new(email="other@example.org"), headers=headers
    )
    same_email = await client.post(
        "/api/v1/admin/users", json=_new(phone="+919000000124"), headers=headers
    )
    assert (same_phone.status_code, same_email.status_code) == (409, 409)
    for bad in (
        _new(phone="12", email="x@example.org"),
        _new(password="short", phone="+919000000125"),
        _new(role="superuser", phone="+919000000126"),
        _new(organization_id=str(uuid.uuid4()), phone="+919000000127"),
        _new(extra="field", phone="+919000000128"),
    ):
        assert (
            await client.post("/api/v1/admin/users", json=bad, headers=headers)
        ).status_code == 422


async def test_a_camp_manager_is_given_a_camp_and_it_moves_with_them(
    client: httpx.AsyncClient, db: AsyncSession, admin: tuple[User, dict[str, str]]
) -> None:
    first = await factories.make_camp(db, name="First")
    second = await factories.make_camp(db, name="Second")
    await db.commit()
    headers = admin[1]

    created = await client.post(
        "/api/v1/admin/users",
        json=_new(role="camp_manager", camp_id=str(first.id)),
        headers=headers,
    )
    user_id = created.json()["id"]
    assert (created.json()["camp_id"], created.json()["camp"]) == (str(first.id), "First")

    moved = await client.patch(
        f"/api/v1/admin/users/{user_id}", json={"camp_id": str(second.id)}, headers=headers
    )
    assert moved.json()["camp"] == "Second"
    await db.refresh(first)
    assert first.manager_id is None

    # Changing them to a coordinator frees their camp.
    changed = await client.patch(
        f"/api/v1/admin/users/{user_id}", json={"role": "coordinator"}, headers=headers
    )
    assert (changed.json()["role"], changed.json()["camp_id"]) == ("coordinator", None)
    await db.refresh(second)
    assert second.manager_id is None

    not_manager = await client.patch(
        f"/api/v1/admin/users/{user_id}", json={"camp_id": str(first.id)}, headers=headers
    )
    assert not_manager.status_code == 422
    no_camp = await client.post(
        "/api/v1/admin/users",
        json=_new(
            role="camp_manager", phone="+919000000130", email=None, camp_id=str(uuid.uuid4())
        ),
        headers=headers,
    )
    assert no_camp.status_code == 422


async def test_taking_a_camp_from_its_manager_has_to_be_asked_for(
    client: httpx.AsyncClient, db: AsyncSession, admin: tuple[User, dict[str, str]]
) -> None:
    camp = await factories.make_camp(db, name="Held")
    await db.commit()
    headers = admin[1]
    first = (
        await client.post(
            "/api/v1/admin/users",
            json=_new(name="First Manager", role="camp_manager", camp_id=str(camp.id)),
            headers=headers,
        )
    ).json()
    second = _new(role="camp_manager", phone="+919000000124", email=None, camp_id=str(camp.id))

    refused = await client.post("/api/v1/admin/users", json=second, headers=headers)
    assert refused.status_code == 409
    assert refused.json()["type"] == "camp-has-manager"
    assert refused.json()["manager_name"] == "First Manager"
    # Nothing was half done: no second account, and the camp is where it was.
    users = (await client.get("/api/v1/admin/users", headers=headers)).json()
    assert [u["camp"] for u in users if u["role"] == "camp_manager"] == ["Held"]

    agreed = await client.post(
        "/api/v1/admin/users", json=second | {"replace_manager": True}, headers=headers
    )
    assert agreed.status_code == 201, agreed.text
    assert agreed.json()["camp"] == "Held"
    history = (
        await client.get("/api/v1/admin/audit", params={"entity_id": first["id"]}, headers=headers)
    ).json()
    assert history[0]["action"] == "replaced_as_manager"

    # The same rule when an existing account is changed.
    back = await client.patch(
        f"/api/v1/admin/users/{first['id']}", json={"camp_id": str(camp.id)}, headers=headers
    )
    assert back.status_code == 409
    taken = await client.patch(
        f"/api/v1/admin/users/{first['id']}",
        json={"camp_id": str(camp.id), "replace_manager": True},
        headers=headers,
    )
    assert taken.json()["camp"] == "Held"
    # Saving the camp a manager already has takes it from nobody.
    again = await client.patch(
        f"/api/v1/admin/users/{first['id']}", json={"camp_id": str(camp.id)}, headers=headers
    )
    assert again.status_code == 200


async def test_names_are_trimmed_and_organisations_are_not_doubled(
    client: httpx.AsyncClient, admin: tuple[User, dict[str, str]]
) -> None:
    headers = admin[1]
    for blank in ("    ", " a "):
        user = await client.post("/api/v1/admin/users", json=_new(name=blank), headers=headers)
        org = await client.post(
            "/api/v1/admin/organizations", json={"name": blank}, headers=headers
        )
        assert (user.status_code, org.status_code) == (422, 422)

    made = await client.post(
        "/api/v1/admin/organizations", json={"name": "  Red Cross  "}, headers=headers
    )
    assert made.json()["name"] == "Red Cross"
    twice = await client.post(
        "/api/v1/admin/organizations", json={"name": "red cross"}, headers=headers
    )
    assert twice.status_code == 409
    assert twice.json()["type"] == "organization-exists"
    # Renaming one to itself, in another case, is not a duplicate.
    renamed = await client.patch(
        f"/api/v1/admin/organizations/{made.json()['id']}",
        json={"name": "RED CROSS"},
        headers=headers,
    )
    assert renamed.status_code == 200
    only_replace = await client.patch(
        f"/api/v1/admin/users/{admin[0].id}", json={"replace_manager": True}, headers=headers
    )
    assert only_replace.status_code == 422


async def test_switching_an_account_off_ends_its_sessions(
    client: httpx.AsyncClient, db: AsyncSession, admin: tuple[User, dict[str, str]]
) -> None:
    headers = admin[1]
    created = (await client.post("/api/v1/admin/users", json=_new(), headers=headers)).json()
    login = await client.post(
        "/api/v1/auth/login", json={"login": "+919000000123", "password": "a-long-password"}
    )
    person = {"Authorization": f"Bearer {login.json()['access_token']}"}
    assert (await client.get("/api/v1/camps", headers=person)).status_code == 200

    off = await client.patch(
        f"/api/v1/admin/users/{created['id']}", json={"is_active": False}, headers=headers
    )
    assert off.json()["is_active"] is False
    assert (await client.get("/api/v1/camps", headers=person)).status_code == 401
    tokens = (
        await db.scalars(
            select(RefreshToken).where(RefreshToken.user_id == uuid.UUID(created["id"]))
        )
    ).all()
    assert tokens and all(t.revoked_at is not None for t in tokens)
    again = await client.post(
        "/api/v1/auth/login", json={"login": "+919000000123", "password": "a-long-password"}
    )
    assert again.status_code == 401

    on = await client.patch(
        f"/api/v1/admin/users/{created['id']}", json={"is_active": True}, headers=headers
    )
    assert on.json()["is_active"] is True


async def test_a_password_reset_replaces_the_old_password(
    client: httpx.AsyncClient, admin: tuple[User, dict[str, str]]
) -> None:
    headers = admin[1]
    created = (await client.post("/api/v1/admin/users", json=_new(), headers=headers)).json()
    await client.patch(
        f"/api/v1/admin/users/{created['id']}",
        json={"password": "brand-new-secret"},
        headers=headers,
    )
    old = await client.post(
        "/api/v1/auth/login", json={"login": "+919000000123", "password": "a-long-password"}
    )
    new = await client.post(
        "/api/v1/auth/login", json={"login": "+919000000123", "password": "brand-new-secret"}
    )
    assert (old.status_code, new.status_code) == (401, 200)


async def test_an_admin_cannot_lock_themselves_out(
    client: httpx.AsyncClient, admin: tuple[User, dict[str, str]]
) -> None:
    user, headers = admin
    url = f"/api/v1/admin/users/{user.id}"
    assert (await client.patch(url, json={"is_active": False}, headers=headers)).status_code == 422
    assert (await client.patch(url, json={"role": "volunteer"}, headers=headers)).status_code == 422
    # Changing their own name is fine, and so is naming the role they already have.
    fine = await client.patch(url, json={"name": "New Name", "role": "admin"}, headers=headers)
    assert fine.status_code == 200 and fine.json()["name"] == "New Name"


@pytest.mark.parametrize("body", [{}, {"name": None}, {"role": None}, {"phone": "+919000000999"}])
async def test_empty_or_unsupported_changes_are_refused(
    client: httpx.AsyncClient, admin: tuple[User, dict[str, str]], body: dict[str, object]
) -> None:
    created = (await client.post("/api/v1/admin/users", json=_new(), headers=admin[1])).json()
    response = await client.patch(
        f"/api/v1/admin/users/{created['id']}", json=body, headers=admin[1]
    )
    assert response.status_code == 422


async def test_users_can_be_searched_and_filtered(
    client: httpx.AsyncClient, db: AsyncSession, admin: tuple[User, dict[str, str]]
) -> None:
    await factories.make_user(db, UserRole.COORDINATOR, name="Anitha Rao")
    await factories.make_user(db, UserRole.VOLUNTEER, name="Anil Kumar", is_active=False)
    await db.commit()
    headers = admin[1]

    by_name = (await client.get("/api/v1/admin/users", params={"q": "ani"}, headers=headers)).json()
    assert {u["name"] for u in by_name} == {"Anitha Rao", "Anil Kumar"}
    only_active = (
        await client.get(
            "/api/v1/admin/users", params={"q": "ani", "is_active": True}, headers=headers
        )
    ).json()
    assert [u["name"] for u in only_active] == ["Anitha Rao"]
    volunteers = (
        await client.get("/api/v1/admin/users", params={"role": "volunteer"}, headers=headers)
    ).json()
    assert [u["name"] for u in volunteers] == ["Anil Kumar"]
    # A search is text, not a pattern.
    wildcard = (await client.get("/api/v1/admin/users", params={"q": "%"}, headers=headers)).json()
    assert len(wildcard) <= 3


async def test_organisations_are_listed_with_their_people_and_can_be_renamed(
    client: httpx.AsyncClient, db: AsyncSession, admin: tuple[User, dict[str, str]]
) -> None:
    headers = admin[1]
    org = (
        await client.post(
            "/api/v1/admin/organizations", json={"name": "Red Cross"}, headers=headers
        )
    ).json()
    await client.post("/api/v1/admin/users", json=_new(organization_id=org["id"]), headers=headers)
    renamed = await client.patch(
        f"/api/v1/admin/organizations/{org['id']}",
        json={"name": "Indian Red Cross"},
        headers=headers,
    )
    assert (renamed.json()["name"], renamed.json()["users"]) == ("Indian Red Cross", 1)
    listed = (await client.get("/api/v1/admin/organizations", headers=headers)).json()
    assert [(o["name"], o["users"]) for o in listed] == [("Indian Red Cross", 1)]
    missing = await client.patch(
        f"/api/v1/admin/organizations/{uuid.uuid4()}", json={"name": "Nobody"}, headers=headers
    )
    assert missing.status_code == 404
    assert (await db.scalars(select(Organization))).all()


async def test_the_audit_log_can_be_searched_by_entity_and_never_holds_passwords(
    client: httpx.AsyncClient, db: AsyncSession, admin: tuple[User, dict[str, str]]
) -> None:
    user, headers = admin
    camp = await factories.make_camp(db, name="Searchable")
    created = (await client.post("/api/v1/admin/users", json=_new(), headers=headers)).json()
    await client.patch(
        f"/api/v1/admin/users/{created['id']}",
        json={"password": "brand-new-secret"},
        headers=headers,
    )
    db.add(AuditEvent(actor_id=user.id, entity_type="camp", entity_id=camp.id, action="updated"))
    await db.commit()

    one_user = (
        await client.get(
            "/api/v1/admin/audit",
            params={"entity_type": "user", "entity_id": created["id"]},
            headers=headers,
        )
    ).json()
    assert [row["action"] for row in one_user] == ["password_reset", "created"]  # newest first
    assert one_user[0]["actor"] == user.name
    camps = (
        await client.get("/api/v1/admin/audit", params={"entity_type": "camp"}, headers=headers)
    ).json()
    assert [row["entity_id"] for row in camps] == [str(camp.id)]
    everything = (await client.get("/api/v1/admin/audit", headers=headers)).text
    assert "brand-new-secret" not in everything and "a-long-password" not in everything
    assert "password_hash" not in everything and "$2b$" not in everything


async def test_only_admins_may_use_it(client: httpx.AsyncClient, as_role: RoleHeaders) -> None:
    for role in (UserRole.COORDINATOR, UserRole.CAMP_MANAGER, UserRole.VOLUNTEER):
        headers = await as_role(role)
        for path in ("/users", "/organizations", "/audit"):
            assert (await client.get(f"/api/v1/admin{path}", headers=headers)).status_code == 403
