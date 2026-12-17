"""Load demo data:  python -m scripts.seed

Safe to run repeatedly. Ids are derived from stable keys and existing rows are left
untouched, so changes made while trying the app survive a second run.
"""

import asyncio
import random
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from ai.embeddings import build_embedder
from ai.geocoding.gazetteer import Place, load_gazetteer
from ai.providers.fake import FakeProvider
from app.auth.passwords import hash_password
from app.config import Settings, get_settings
from app.db.base import Base
from app.db.geo import make_point
from app.db.models import (
    AuditEvent,
    CampInventory,
    HelpRequest,
    IntakeChannel,
    Organization,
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
from app.db.session import build_engine, build_sessionmaker
from app.intake.tracking import tracking_code_from_bytes
from scripts import seed_data as data

_NAMESPACE = uuid.UUID("6f1d3c52-8a0b-4f57-9d0e-2b7a5c4e1a90")
_CLAIMED_STATUSES = {
    RequestStatus.CLAIMED,
    RequestStatus.EN_ROUTE,
    RequestStatus.ON_SITE,
    RequestStatus.RESOLVED,
    RequestStatus.UNREACHABLE,
}
_ACTIVE_STATUSES = {RequestStatus.CLAIMED, RequestStatus.EN_ROUTE, RequestStatus.ON_SITE}


def seed_id(kind: str, key: object) -> uuid.UUID:
    return uuid.uuid5(_NAMESPACE, f"{kind}:{key}")


def _places() -> dict[str, Place]:
    return {place.name: place for place in load_gazetteer()}


def _near(place: Place, rng: random.Random, spread: float = 0.004) -> tuple[float, float]:
    return place.lat + rng.uniform(-spread, spread), place.lng + rng.uniform(-spread, spread)


async def _insert(session: AsyncSession, model: type[Base], rows: list[dict[str, Any]]) -> None:
    await session.execute(insert(model).values(rows).on_conflict_do_nothing())


async def _seed_accounts(session: AsyncSession, settings: Settings) -> None:
    rng = random.Random(1)
    places = _places()
    password_hash = await hash_password(
        settings.demo_password.get_secret_value(), settings.bcrypt_rounds
    )
    await _insert(
        session,
        Organization,
        [{"id": seed_id("org", name), "name": name} for name in data.ORGANIZATIONS],
    )
    await _insert(
        session,
        User,
        [
            {
                "id": seed_id("user", account.email),
                "organization_id": seed_id("org", data.ORGANIZATIONS[account.organization]),
                "name": account.name,
                "phone": f"+91900000{number:04d}",
                "email": account.email,
                "password_hash": password_hash,
                "role": account.role,
            }
            for number, account in enumerate(data.ACCOUNTS, start=1)
        ],
    )
    await _insert(
        session,
        VolunteerProfile,
        [
            {
                "user_id": seed_id("user", account.email),
                "capabilities": list(account.capabilities),
                "is_available": True,
                "last_location": make_point(*_near(places[account.area or "Velachery"], rng)),
                "last_seen_at": datetime.now(UTC),
            }
            for account in data.ACCOUNTS
            if account.role is UserRole.VOLUNTEER
        ],
    )


async def _seed_camps(session: AsyncSession) -> None:
    rng = random.Random(2)
    places = _places()
    camps: list[dict[str, Any]] = []
    stock: list[dict[str, Any]] = []
    for index, (area, building, capacity, percent, is_open) in enumerate(data.CAMPS):
        camp_id = seed_id("camp", area)
        camps.append(
            {
                "id": camp_id,
                "name": f"{area} {building}",
                "location": make_point(*_near(places[area], rng, 0.003)),
                "address": f"{area}, Chennai",
                "area": area,
                "capacity": capacity,
                "occupancy": capacity * percent // 100,
                "manager_id": seed_id("user", "camp@demo") if index == 0 else None,
                "is_open": is_open,
            }
        )
        for position, (item, threshold) in enumerate(data.INVENTORY.items()):
            # Every fourth camp is running low on one item, so the dashboard has something to show.
            low = index % 4 == 1 and position == index % len(data.INVENTORY)
            quantity = threshold // 2 if low else threshold * rng.randint(2, 6)
            stock.append(
                {"camp_id": camp_id, "item": item, "quantity": quantity, "low_threshold": threshold}
            )
    await _insert(session, ReliefCamp, camps)
    await _insert(session, CampInventory, stock)


def _request_rows(now: datetime) -> tuple[list[dict[str, Any]], ...]:
    """Builds (clusters, raw_messages, help_requests) for the forty demo requests."""
    rng = random.Random(3)
    places = _places()
    volunteers = [a for a in data.ACCOUNTS if a.role is UserRole.VOLUNTEER]
    messages: list[dict[str, Any]] = []
    requests: list[dict[str, Any]] = []
    clusters: list[dict[str, Any]] = []
    next_volunteer = 0

    def add(
        index: int,
        status: RequestStatus,
        text: str,
        place: Place | None,
        point: tuple[float, float] | None,
        age: timedelta,
        fields: dict[str, Any],
    ) -> dict[str, Any]:
        nonlocal next_volunteer
        message_id = seed_id("message", index)
        created = now - age
        phone = f"+91900001{index:04d}"
        trace_id = seed_id("trace", index).hex
        claimed_by = claimed_at = resolved_at = None
        if status in _CLAIMED_STATUSES:
            claimed_by = seed_id("user", volunteers[next_volunteer % len(volunteers)].email)
            next_volunteer += 1
            claimed_at = created + age / 3
        if status is RequestStatus.RESOLVED:
            resolved_at = created + age * 2 / 3
        messages.append(
            {
                "id": message_id,
                "channel": rng.choice(list(IntakeChannel)),
                "sender_phone": phone,
                "body": text,
                "received_at": created,
                "processing_status": ProcessingStatus.PROCESSED,
                "attempts": 1,
                "tracking_code": tracking_code_from_bytes(message_id.bytes),
                "trace_id": trace_id,
            }
        )
        row = {
            "id": seed_id("request", index),
            "raw_message_id": message_id,
            "cluster_id": None,
            "is_primary": True,
            "location": make_point(*point) if point else None,
            "location_text": place.name if place else None,
            "area": place.name if place else None,
            "description": text,
            "contact_phone": phone,
            "status": status,
            "claimed_by": claimed_by,
            "claimed_at": claimed_at,
            "resolved_at": resolved_at,
            "trace_id": trace_id,
            "created_at": created,
            "updated_at": resolved_at or claimed_at or created,
        } | fields
        requests.append(row)
        return row

    points: dict[int, tuple[Place, data.Scenario, tuple[float, float]]] = {}
    for index, status in enumerate(data.STATUS_PLAN):
        scenario = data.SCENARIOS[index % len(data.SCENARIOS)]
        place = places[data.REQUEST_AREAS[index % len(data.REQUEST_AREAS)]]
        point = _near(place, rng)
        points[index] = (place, scenario, point)
        confidence = round(rng.uniform(0.74, 0.96), 2)
        review_reasons: list[str] = []
        if status is RequestStatus.NEEDS_REVIEW:
            if scenario.urgency is UrgencyLevel.CRITICAL:
                review_reasons.append("critical")
            else:
                confidence = round(rng.uniform(0.45, 0.68), 2)
                review_reasons.append("low_ai_confidence")
        add(
            index,
            status,
            scenario.text.format(area=place.name, area_ta=place.aliases[0]),
            place,
            point,
            timedelta(minutes=rng.randint(15, 340)),
            {
                "geocode_confidence": round(rng.uniform(0.78, 0.98), 2),
                "need_types": list(scenario.need_types),
                "people_count": scenario.people_count,
                "vulnerable": list(scenario.vulnerable),
                "water_level": scenario.water_level,
                "summary_en": scenario.summary_en,
                "urgency": scenario.urgency,
                "urgency_reasons": list(scenario.reasons),
                "ai_confidence": confidence,
                "is_spam": False,
                "review_reasons": review_reasons,
            },
        )

    spam_index = len(data.STATUS_PLAN)
    add(
        spam_index,
        RequestStatus.REJECTED,
        data.SPAM_TEXT,
        None,
        None,
        timedelta(minutes=90),
        {
            "geocode_confidence": None,
            "need_types": [],
            "people_count": None,
            "vulnerable": [],
            "water_level": None,
            "summary_en": "Forwarded message about a relief payment link.",
            "urgency": UrgencyLevel.LOW,
            "urgency_reasons": ["R10: no other rule matched"],
            "ai_confidence": 0.93,
            "is_spam": True,
            "review_reasons": ["possible_spam"],
        },
    )

    # Two later reports of incidents already on the board, merged into them.
    for offset, original in enumerate(data.DUPLICATED_OPEN_INDEXES, start=1):
        place, scenario, (lat, lng) = points[original]
        primary = requests[original]
        cluster_id = seed_id("cluster", original)
        clusters.append({"id": cluster_id, "primary_request_id": primary["id"], "member_count": 2})
        duplicate = add(
            spam_index + offset,
            RequestStatus.MERGED,
            f"Please help, {place.name}: {scenario.summary_en}",
            place,
            (lat + 0.0006, lng + 0.0004),
            now - primary["created_at"] - timedelta(minutes=6),
            {
                key: primary[key]
                for key in (
                    "geocode_confidence",
                    "need_types",
                    "people_count",
                    "vulnerable",
                    "water_level",
                    "summary_en",
                    "urgency",
                    "urgency_reasons",
                    "ai_confidence",
                    "is_spam",
                )
            }
            | {"review_reasons": ["possible_duplicate"]},
        )
        primary["cluster_id"] = duplicate["cluster_id"] = cluster_id
        duplicate["is_primary"] = False

    return clusters, messages, requests


async def _add_ai_fields(rows: list[dict[str, Any]], settings: Settings) -> None:
    """What the pipeline records besides the facts: the words it relied on, where the location
    came from and the embedding. Without them the explain panel is empty and a new report about a
    demo incident is never recognised as a duplicate.

    The built-in keyword reader is used whatever LLM_PROVIDER says, so seeding makes no model
    calls. The embedder is the configured one, because its vectors are compared with new ones.
    """
    reader = FakeProvider()
    readings = [reader.read(row["description"]) for row in rows]
    real = [(row, r) for row, r in zip(rows, readings, strict=True) if not row["is_spam"]]
    vectors = await build_embedder(settings).embed(
        [f"{r.summary_en} | {r.location_text or row['location_text']}" for row, r in real]
    )
    for row, reading in zip(rows, readings, strict=True):
        row["ai_evidence"] = dict(reading.evidence) or None
        row["geocode_source"] = "gazetteer" if row["location"] is not None else None
        row["embedding"] = None
    for (row, _), vector in zip(real, vectors, strict=True):
        row["embedding"] = vector


async def _seed_requests(session: AsyncSession, settings: Settings) -> None:
    clusters, messages, requests = _request_rows(datetime.now(UTC))
    await _add_ai_fields(requests, settings)
    await _insert(session, RequestCluster, clusters)
    await _insert(session, RawMessage, messages)
    created = await session.execute(
        insert(HelpRequest).values(requests).on_conflict_do_nothing().returning(HelpRequest.id)
    )
    new_ids = set(created.scalars())
    events = [
        {
            "entity_type": "help_request",
            "entity_id": row["id"],
            "action": "created",
            "after": {"status": row["status"].value, "urgency": row["urgency"].value},
            "trace_id": row["trace_id"],
            "created_at": row["created_at"],
        }
        for row in requests
        if row["id"] in new_ids
    ]
    if events:
        await session.execute(insert(AuditEvent).values(events))

    # Volunteers already on a task are not available for another. The demo logins stay
    # on duty, so that the volunteer app can be tried with them.
    demo = {seed_id("user", account.email) for account in data.ACCOUNTS}
    busy = [
        row["claimed_by"]
        for row in requests
        if row["id"] in new_ids
        and row["status"] in _ACTIVE_STATUSES
        and row["claimed_by"] not in demo
    ]
    if busy:
        await session.execute(
            VolunteerProfile.__table__.update()  # type: ignore[attr-defined]
            .where(VolunteerProfile.user_id.in_(busy))
            .values(is_available=False)
        )


async def seed(session: AsyncSession, settings: Settings) -> dict[str, int]:
    """Writes the demo data in one transaction and returns row counts."""
    if not settings.demo_mode:
        raise RuntimeError("Refusing to create demo accounts: DEMO_MODE is not true.")
    await _seed_accounts(session, settings)
    await _seed_camps(session)
    await _seed_requests(session, settings)
    await session.commit()
    counted = (Organization, User, VolunteerProfile, ReliefCamp, CampInventory, HelpRequest)
    return {
        model.__tablename__: await session.scalar(select(func.count()).select_from(model)) or 0
        for model in counted
    }


async def main() -> None:
    settings = get_settings()
    engine = build_engine(settings.database_url)
    try:
        async with build_sessionmaker(engine)() as session:
            counts = await seed(session, settings)
    finally:
        await engine.dispose()
    print("Seeded. Rows now in the database:")
    for table, count in counts.items():
        print(f"  {table:<20} {count}")


if __name__ == "__main__":
    asyncio.run(main())
