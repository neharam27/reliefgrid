"""Checks the database after a load test:  python -m scripts.loadtest_verify intake|claims ...

`intake` takes the log k6 wrote of every message the API acknowledged, waits for the queue to
drain, and then looks for each one in the database. A message is lost if the API said yes and
the database has no row for it, or if it was processed and has no help request.

`claims` takes the log of every claim attempt and the tasks they were aimed at, and checks that
no task was won by two people and that the database agrees with the one winner.

Both write a JSON result for loadtest/report.py. They only read.
"""

import argparse
import asyncio
import json
import re
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

from sqlalchemy import text

from app.config import get_settings
from app.db.session import build_engine, build_sessionmaker

_ACCEPTED = re.compile(r"ACCEPTED (\S+) (\S+) (\d+) (\d+)")
_CLAIM = re.compile(r"CLAIM (\S+) (\S+) (\d+)")


def _read_accepted(path: Path) -> list[tuple[str, str, int, int]]:
    seen: dict[str, tuple[str, str, int, int]] = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if match := _ACCEPTED.search(line):
            channel, key, status, at_ms = match.groups()
            # The first acknowledgement of a key is the one that counts; a repeat is a retry.
            seen.setdefault(f"{channel}:{key}", (channel, key, int(status), int(at_ms)))
    return list(seen.values())


async def _intake(args: argparse.Namespace) -> dict[str, Any]:
    acknowledged = _read_accepted(args.sent)
    keys = {f"{channel}:{key}" for channel, key, _, _ in acknowledged}
    last_ack_ms = max((at for _, _, _, at in acknowledged), default=0)
    settings = get_settings()
    engine = build_engine(settings.database_url, pool_size=2, max_overflow=0)
    sessions = build_sessionmaker(engine)
    params = {"prefix": f"{args.run}-%"}
    try:
        async with sessions() as session:
            deadline = time.monotonic() + args.wait
            while True:
                counts = {
                    row[0]: row[1]
                    for row in await session.execute(
                        text(
                            "SELECT processing_status::text, count(*) FROM raw_messages "
                            "WHERE split_part(idempotency_key, ':', 2) LIKE :prefix GROUP BY 1"
                        ),
                        params,
                    )
                }
                waiting = counts.get("pending", 0) + counts.get("processing", 0)
                print(f"  waiting for the queue to drain: {waiting} left", flush=True)
                await session.rollback()  # a fresh snapshot on every look
                if waiting == 0 or time.monotonic() > deadline:
                    break
                await asyncio.sleep(5)

            rows = (
                await session.execute(
                    text(
                        "SELECT r.idempotency_key, r.processing_status::text, r.attempts, "
                        "       extract(epoch FROM r.received_at) AS received, "
                        "       h.id IS NOT NULL AS has_request, "
                        "       extract(epoch FROM h.created_at) AS created "
                        "FROM raw_messages r LEFT JOIN help_requests h ON h.raw_message_id = r.id "
                        "WHERE split_part(r.idempotency_key, ':', 2) LIKE :prefix"
                    ),
                    params,
                )
            ).all()
    finally:
        await engine.dispose()

    in_db = {row[0] for row in rows}
    lost = sorted(keys - in_db)
    unexpected = len(in_db - keys)
    by_status: dict[str, int] = defaultdict(int)
    processed_without_request = 0
    created_times: list[float] = []
    for _, status, _, _, has_request, created in rows:
        by_status[status] += 1
        if status == "processed" and not has_request:
            processed_without_request += 1
        if created is not None:
            created_times.append(float(created))
    redelivered = sum(1 for row in rows if row[2] > 1)
    drained_at = max(created_times, default=0.0)
    buckets: dict[int, int] = defaultdict(int)
    for moment in created_times:
        buckets[int(moment // 5 * 5)] += 1
    received = [float(row[3]) for row in rows]
    return {
        "run": args.run,
        "acknowledged": len(keys),
        "rows_found": len(rows),
        "lost": len(lost),
        "lost_examples": lost[:5],
        "found_but_never_acknowledged": unexpected,
        "processed": by_status.get("processed", 0),
        "failed": by_status.get("failed", 0),
        "still_waiting": by_status.get("pending", 0) + by_status.get("processing", 0),
        "processed_without_request": processed_without_request,
        "duplicate_requests": 0,  # help_requests.raw_message_id is unique, so none can exist
        "redelivered": redelivered,
        "first_received_epoch": min(received, default=0.0),
        "last_acknowledged_epoch": last_ack_ms / 1000,
        "last_request_created_epoch": drained_at,
        "seconds_to_drain_after_last_ack": round(max(drained_at - last_ack_ms / 1000, 0), 1),
        "processed_per_5s": {str(k): v for k, v in sorted(buckets.items())},
    }


async def _claims(args: argparse.Namespace) -> dict[str, Any]:
    tasks: list[str] = json.loads(args.tasks.read_text(encoding="utf-8"))["tasks"]
    wins: dict[str, set[str]] = defaultdict(set)
    statuses: dict[int, int] = defaultdict(int)
    attempts = 0
    for line in args.log.read_text(encoding="utf-8", errors="replace").splitlines():
        if match := _CLAIM.search(line):
            task, volunteer, status = match.group(1), match.group(2), int(match.group(3))
            attempts += 1
            statuses[status] += 1
            if status == 200:
                wins[task].add(volunteer)
    settings = get_settings()
    engine = build_engine(settings.database_url, pool_size=2, max_overflow=0)
    sessions = build_sessionmaker(engine)
    try:
        async with sessions() as session:
            rows = (
                await session.execute(
                    text(
                        "SELECT id::text, status::text, claimed_by::text, version "
                        "FROM help_requests WHERE id::text = ANY(:ids)"
                    ),
                    {"ids": tasks},
                )
            ).all()
    finally:
        await engine.dispose()
    database = {row[0]: row for row in rows}
    double = [task for task in tasks if len(wins[task]) > 1]
    nobody = [task for task in tasks if not wins[task]]
    disagree = [
        task
        for task in tasks
        if len(wins[task]) == 1
        and (
            task not in database
            or database[task][2] != next(iter(wins[task]))
            or database[task][1] != "claimed"
            or database[task][3] != 2
        )
    ]
    return {
        "tasks": len(tasks),
        "attempts": attempts,
        "responses": {str(k): v for k, v in sorted(statuses.items())},
        "double_claims": len(double),
        "tasks_nobody_won": len(nobody),
        "database_disagrees": len(disagree),
        "claimed_in_database": sum(1 for row in rows if row[1] == "claimed"),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    intake = sub.add_parser("intake")
    intake.add_argument("--sent", type=Path, required=True, help="the k6 log of acknowledged keys")
    intake.add_argument("--run", required=True, help="the run id the keys start with")
    intake.add_argument("--wait", type=int, default=900, help="seconds to wait for the drain")
    intake.add_argument("--out", type=Path, required=True)
    claims = sub.add_parser("claims")
    claims.add_argument("--log", type=Path, required=True)
    claims.add_argument("--tasks", type=Path, required=True)
    claims.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    result = asyncio.run(_intake(args) if args.mode == "intake" else _claims(args))
    args.out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    shown = {k: v for k, v in result.items() if k != "processed_per_5s"}
    print(json.dumps(shown, indent=2))
    bad = (
        result.get("lost", 0)
        + result.get("processed_without_request", 0)
        + result.get("still_waiting", 0)
        + result.get("double_claims", 0)
        + result.get("database_disagrees", 0)
    )
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
