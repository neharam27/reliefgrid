"""Camp reads and the two things a camp manager changes: who is there, and what is in stock."""

import uuid
from typing import Any

from geoalchemy2 import Geography, Geometry
from sqlalchemy import cast, delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit import service as audit
from app.camps.schemas import (
    CampDetail,
    CampOut,
    CampPatch,
    InventoryItem,
    InventoryPut,
    NearbyCamp,
    item_key,
)
from app.db.geo import make_point
from app.db.models import CampInventory, ReliefCamp, User, UserRole
from app.errors import ForbiddenError, NotFoundError, UnprocessableError

# A camp may take in more people than it has beds for, but not without limit.
OVERFILL_PERCENT = 120
INVENTORY_LIMIT = 100


def occupancy_limit(capacity: int) -> int:
    return capacity * OVERFILL_PERCENT // 100


def _is_low(row: CampInventory) -> bool:
    return row.quantity <= row.low_threshold


def to_out(camp: ReliefCamp, lat: float, lng: float, low_items: list[str]) -> CampOut:
    return CampOut(
        id=camp.id,
        name=camp.name,
        area=camp.area,
        address=camp.address,
        lat=lat,
        lng=lng,
        capacity=camp.capacity,
        occupancy=camp.occupancy,
        free=max(0, camp.capacity - camp.occupancy),
        is_open=camp.is_open,
        over_capacity=camp.occupancy > camp.capacity,
        low_items=low_items,
        updated_at=camp.updated_at,
    )


async def _low_items(
    session: AsyncSession, camp_ids: list[uuid.UUID] | None
) -> dict[Any, list[str]]:
    query = (
        select(CampInventory.camp_id, CampInventory.item)
        .where(CampInventory.quantity <= CampInventory.low_threshold)
        .order_by(CampInventory.item)
    )
    if camp_ids is not None:
        query = query.where(CampInventory.camp_id.in_(camp_ids))
    low: dict[Any, list[str]] = {}
    for camp_id, item in await session.execute(query):
        low.setdefault(camp_id, []).append(item)
    return low


async def list_camps(session: AsyncSession) -> list[CampOut]:
    low = await _low_items(session, None)
    point = cast(ReliefCamp.location, Geometry)
    rows = await session.execute(
        select(ReliefCamp, func.ST_Y(point), func.ST_X(point)).order_by(ReliefCamp.name)
    )
    return [to_out(camp, lat, lng, low.get(camp.id, [])) for camp, lat, lng in rows]


async def get_camp(session: AsyncSession, camp_id: uuid.UUID, *, lock: bool = False) -> ReliefCamp:
    query = select(ReliefCamp).where(ReliefCamp.id == camp_id)
    if lock:
        query = query.with_for_update()
    camp = await session.scalar(query.execution_options(populate_existing=True))
    if camp is None:
        raise NotFoundError("No such camp.")
    return camp


async def camp_out(session: AsyncSession, camp: ReliefCamp) -> CampOut:
    point = cast(ReliefCamp.location, Geometry)
    lat, lng = (
        await session.execute(
            select(func.ST_Y(point), func.ST_X(point)).where(ReliefCamp.id == camp.id)
        )
    ).one()
    low = await _low_items(session, [camp.id])
    return to_out(camp, lat, lng, low.get(camp.id, []))


async def camp_detail(session: AsyncSession, camp: ReliefCamp) -> CampDetail:
    out = await camp_out(session, camp)
    rows = await session.scalars(
        select(CampInventory)
        .where(CampInventory.camp_id == camp.id)
        .order_by(CampInventory.item)
        .execution_options(populate_existing=True)  # the upsert bypassed loaded rows
    )
    return CampDetail(
        **out.model_dump(),
        max_occupancy=occupancy_limit(camp.capacity),
        inventory=[
            InventoryItem(
                item=row.item,
                quantity=row.quantity,
                low_threshold=row.low_threshold,
                is_low=_is_low(row),
            )
            for row in rows
        ],
    )


def ensure_may_edit(user: User, camp: ReliefCamp) -> None:
    """A manager changes only their own camp. Coordinators and admins may change any."""
    if user.role is UserRole.CAMP_MANAGER and camp.manager_id != user.id:
        raise ForbiddenError("You manage a different camp.")


async def nearest(session: AsyncSession, lat: float, lng: float, limit: int) -> list[NearbyCamp]:
    """Open camps with a free place, nearest first."""
    here = cast(make_point(lat, lng), Geography)
    distance = func.ST_Distance(ReliefCamp.location, here)
    point = cast(ReliefCamp.location, Geometry)
    rows = await session.execute(
        select(ReliefCamp, func.ST_Y(point), func.ST_X(point), distance)
        .where(ReliefCamp.is_open, ReliefCamp.occupancy < ReliefCamp.capacity)
        .order_by(distance, ReliefCamp.name)
        .limit(limit)
    )
    camps = list(rows)
    low = await _low_items(session, [camp.id for camp, *_ in camps])
    return [
        NearbyCamp(
            **to_out(camp, clat, clng, low.get(camp.id, [])).model_dump(),
            distance_m=round(metres),
        )
        for camp, clat, clng, metres in camps
    ]


async def update_camp(
    session: AsyncSession,
    camp_id: uuid.UUID,
    patch: CampPatch,
    actor: User,
    trace_id: str | None,
) -> CampOut:
    """Applies a change under a row lock, so two phones cannot overwrite each other."""
    camp = await get_camp(session, camp_id, lock=True)
    ensure_may_edit(actor, camp)
    before = {
        "occupancy": camp.occupancy,
        "capacity": camp.capacity,
        "is_open": camp.is_open,
    }
    capacity = patch.capacity if patch.capacity is not None else camp.capacity
    occupancy = camp.occupancy
    if patch.occupancy is not None:
        occupancy = patch.occupancy
    elif patch.occupancy_delta is not None:
        occupancy += patch.occupancy_delta
    if occupancy < 0:
        raise UnprocessableError("A camp cannot have fewer than nobody.")
    if occupancy > occupancy_limit(capacity):
        raise UnprocessableError(
            f"This camp may record at most {occupancy_limit(capacity)} people "
            f"({OVERFILL_PERCENT}% of its {capacity} beds).",
            extra={"max_occupancy": occupancy_limit(capacity)},
        )
    camp.capacity = capacity
    camp.occupancy = occupancy
    if patch.is_open is not None:
        camp.is_open = patch.is_open
    after = {"occupancy": camp.occupancy, "capacity": camp.capacity, "is_open": camp.is_open}
    if after != before:
        audit.record(
            session,
            entity_type="camp",
            entity_id=camp.id,
            action="updated",
            actor_id=actor.id,
            before=before,
            after=after,
            trace_id=trace_id,
        )
    await session.commit()
    await session.refresh(camp)
    return await camp_out(session, camp)


async def put_inventory(
    session: AsyncSession,
    camp_id: uuid.UUID,
    body: InventoryPut,
    actor: User,
    trace_id: str | None,
) -> CampDetail:
    """Adds or updates the items named. Items not named are left as they are."""
    camp = await get_camp(session, camp_id, lock=True)
    ensure_may_edit(actor, camp)
    known = {
        row.item: row
        for row in await session.scalars(
            select(CampInventory).where(CampInventory.camp_id == camp.id)
        )
    }
    new_items = [entry.item for entry in body.items if entry.item not in known]
    if len(known) + len(new_items) > INVENTORY_LIMIT:
        raise UnprocessableError(f"A camp can list at most {INVENTORY_LIMIT} items.")

    changes: dict[str, Any] = {}
    for entry in body.items:
        old = known.get(entry.item)
        if old is None or (old.quantity, old.low_threshold) != (
            entry.quantity,
            entry.low_threshold,
        ):
            changes[entry.item] = {
                "quantity": entry.quantity,
                "low_threshold": entry.low_threshold,
            }
    if changes:
        statement = insert(CampInventory).values(
            [{"camp_id": camp.id, "item": item, **values} for item, values in changes.items()]
        )
        await session.execute(
            statement.on_conflict_do_update(
                index_elements=["camp_id", "item"],
                set_={
                    "quantity": statement.excluded.quantity,
                    "low_threshold": statement.excluded.low_threshold,
                    "updated_at": func.now(),
                },
            )
        )
        await session.execute(
            update(ReliefCamp).where(ReliefCamp.id == camp.id).values(updated_at=func.now())
        )
        audit.record(
            session,
            entity_type="camp",
            entity_id=camp.id,
            action="inventory_updated",
            actor_id=actor.id,
            before={item: _stock(known.get(item)) for item in changes},
            after={item: _stock_values(values) for item, values in changes.items()},
            trace_id=trace_id,
        )
    await session.commit()
    await session.refresh(camp)
    return await camp_detail(session, camp)


async def remove_item(
    session: AsyncSession,
    camp_id: uuid.UUID,
    item: str,
    actor: User,
    trace_id: str | None,
) -> CampDetail:
    """Takes an item off the list: a typo, or something the camp no longer keeps."""
    camp = await get_camp(session, camp_id, lock=True)
    ensure_may_edit(actor, camp)
    row = await session.get(CampInventory, (camp.id, item_key(item)))
    if row is None:
        raise NotFoundError("This camp does not list that item.")
    audit.record(
        session,
        entity_type="camp",
        entity_id=camp.id,
        action="inventory_removed",
        actor_id=actor.id,
        before={row.item: _stock(row)},
        after={row.item: None},
        trace_id=trace_id,
    )
    await session.execute(
        delete(CampInventory).where(
            CampInventory.camp_id == camp.id, CampInventory.item == row.item
        )
    )
    await session.execute(
        update(ReliefCamp).where(ReliefCamp.id == camp.id).values(updated_at=func.now())
    )
    await session.commit()
    await session.refresh(camp)
    return await camp_detail(session, camp)


def _stock(row: CampInventory | None) -> dict[str, int] | None:
    return None if row is None else {"quantity": row.quantity, "low": row.low_threshold}


def _stock_values(values: dict[str, int]) -> dict[str, int]:
    return {"quantity": values["quantity"], "low": values["low_threshold"]}
