"""Replays a flood night against a running stack:  python -m scripts.simulate_flood

600 messages over six simulated hours, about a sixth of them repeat reports, plus 25
volunteers working through them and camps filling up. At --speed 120 it takes three minutes.
The dashboard's timeline follows it. Demo mode only; every person and number is made up.
"""

import argparse
import asyncio
import sys

import httpx
from pydantic import ValidationError

from app.config import get_settings
from app.demo.replay import control
from app.demo.replay.schemas import ReplayStart, ReplayStatus
from app.demo.replay.state import ReplayStore
from app.errors import AppError
from app.logging import configure_logging
from app.resources import Resources


def _clock(sim_seconds: float) -> str:
    return f"{int(sim_seconds // 3600):02d}:{int(sim_seconds % 3600 // 60):02d}"


def _line(status: ReplayStatus) -> str:
    return (
        f"{_clock(status.sim_seconds)}  sent {status.sent}/{status.count}"
        f"  failed {status.failed}  approved {status.approved}"
        f"  claimed {status.claimed}  resolved {status.resolved}"
    )


async def _main(api: str, options: ReplayStart) -> int:
    settings = get_settings()
    if not settings.demo_mode:
        print("Refusing to run: DEMO_MODE is not true.", file=sys.stderr)
        return 1
    configure_logging("WARNING")
    resources = Resources.create(settings)
    store = ReplayStore(resources.redis)
    try:
        night, status = control.plan(options)
        assert status.run_id is not None  # noqa: S101 - plan() always sets it
        if not await store.acquire(status.run_id):
            print("A replay is already running.", file=sys.stderr)
            return 1
        print(f"Night {status.seed}: {status.count} messages at {status.speed:g}x")
        seen = 0

        async def report(current: ReplayStatus) -> None:
            nonlocal seen
            seen += 1
            if seen % 5 == 0:
                print(_line(current), flush=True)

        async with httpx.AsyncClient(base_url=api, timeout=30) as client:
            status = await control.play(resources, client, night, status, report)
        print(_line(status))
        print(f"Replay {status.state}.")
        return 0 if status.state != "failed" and status.failed == 0 else 1
    finally:
        await resources.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Replay a flood night against a running API.")
    parser.add_argument("--api", default="http://127.0.0.1:8000", help="API base address")
    parser.add_argument("--speed", type=float, default=120, help="simulated seconds per second")
    parser.add_argument("--count", type=int, default=600, help="messages in the night")
    parser.add_argument("--seed", type=int, help="repeat a particular night")
    args = parser.parse_args()
    try:
        options = ReplayStart(speed=args.speed, count=args.count, seed=args.seed)
    except ValidationError as error:
        parser.error("; ".join(f"--{e['loc'][0]}: {e['msg']}" for e in error.errors()))
    try:
        sys.exit(asyncio.run(_main(args.api, options)))
    except AppError as error:
        print(error.detail, file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
