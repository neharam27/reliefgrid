"""Open tasks for the claim storm:  python -m scripts.loadtest_prepare --tasks 50 --out tasks.json

Writes N fresh open requests (each with its raw message, as a processed report would have) and
saves their ids for loadtest/claim_storm.js. Demo mode only. Every one is marked in its
description so that it is easy to tell from seeded data.
"""

import argparse
import asyncio
import json
import uuid
from pathlib import Path

from app.config import get_settings
from app.db.geo import make_point
from app.db.models import (
    HelpRequest,
    IntakeChannel,
    ProcessingStatus,
    RawMessage,
    RequestStatus,
    UrgencyLevel,
)
from app.db.session import build_engine, build_sessionmaker
from app.intake.tracking import tracking_code_from_bytes

VELACHERY = (12.9815, 80.2180)
MARK = "[loadtest claim storm]"


async def _create(count: int) -> list[str]:
    settings = get_settings()
    if not settings.demo_mode:
        raise SystemExit("Refusing to run: DEMO_MODE is not true.")
    engine = build_engine(settings.database_url)
    sessions = build_sessionmaker(engine)
    ids: list[str] = []
    try:
        async with sessions() as session:
            for _ in range(count):
                message = RawMessage(
                    channel=IntakeChannel.WEB_FORM,
                    body=f"{MARK} water at knee level, need food",
                    processing_status=ProcessingStatus.PROCESSED,
                    tracking_code=tracking_code_from_bytes(uuid.uuid4().bytes),
                )
                session.add(message)
                await session.flush()
                request = HelpRequest(
                    raw_message_id=message.id,
                    status=RequestStatus.OPEN,
                    urgency=UrgencyLevel.MEDIUM,
                    location=make_point(*VELACHERY),
                    need_types=["food"],
                    description=f"{MARK} water at knee level, need food",
                )
                session.add(request)
                await session.flush()
                ids.append(str(request.id))
            await session.commit()
    finally:
        await engine.dispose()
    return ids


def main() -> None:
    parser = argparse.ArgumentParser(description="Create open tasks for the claim storm.")
    parser.add_argument("--tasks", type=int, default=50)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    ids = asyncio.run(_create(args.tasks))
    args.out.write_text(json.dumps({"tasks": ids}), encoding="utf-8")
    print(f"{len(ids)} open tasks written to {args.out}")


if __name__ == "__main__":
    main()
