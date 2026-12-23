"""Scores the AI pipeline on the labelled messages and writes the numbers as JSON.

    uv run python -m ai.eval.run_eval --provider fake --embedder fake
    uv run python -m ai.eval.run_eval --provider fake --limit 50 --check

`--check` fails when a score is lower than the committed baseline by more than the tolerance.
A provider that calls a paid API needs `--confirm-paid`, because it makes one call per message.
"""

import argparse
import asyncio
import json
import random
import sys
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from ai.embeddings import build_embedder
from ai.eval import metrics
from ai.eval.metrics import Row
from ai.geocoding.chain import GazetteerGeocoder
from ai.geocoding.gazetteer import load_gazetteer
from ai.pipeline import Analyser
from ai.prompts import system_prompt, user_content
from ai.providers import build_provider
from ai.schemas import extraction_json_schema
from app.config import Settings

HERE = Path(__file__).parent
DATASET = HERE / "dataset.jsonl"
BASELINE = HERE / "baseline_fake.json"
RESULTS = HERE / "results"
THRESHOLDS = (0.5, 0.6, 0.7, 0.75, 0.8, 0.85, 0.9, 0.95, 0.98)
TOLERANCE = 0.02
# For the cost estimate: a rough size for a token and for one answer.
CHARS_PER_TOKEN = 4
ANSWER_TOKENS = 200
# Scores that must not fall; the others are reported but not gated.
GATED = (
    ("need_types", "f1"),
    ("vulnerable", "f1"),
    ("spam", "f1"),
    ("people_count_accuracy",),
    ("water_level_accuracy",),
    ("location_accuracy",),
    ("urgency_accuracy",),
    ("critical_recall",),
    ("duplicates", "f1"),
)


def load(limit: int | None) -> list[dict[str, Any]]:
    rows = [json.loads(line) for line in DATASET.read_text(encoding="utf-8").splitlines() if line]
    if limit is not None and limit < len(rows):
        # The same subset every time, spread over the whole file, so a baseline stays valid.
        chosen = sorted(random.Random(0).sample(range(len(rows)), limit))
        rows = [rows[i] for i in chosen]
    return rows


def _point(value: Any) -> tuple[float, float] | None:
    return None if value is None else (float(value[0]), float(value[1]))


def saved_rows(checkpoint: Path | None) -> dict[str, Row]:
    """What an earlier, interrupted run finished, by message id."""
    if checkpoint is None or not checkpoint.exists():
        return {}
    found: dict[str, Row] = {}
    for line in checkpoint.read_text(encoding="utf-8").splitlines():
        if line.strip():
            data = json.loads(line)
            data["gold_point"] = _point(data["gold_point"])
            data["point"] = _point(data["point"])
            found[data["id"]] = Row(**data)
    return found


async def run(
    settings: Settings,
    rows: list[dict[str, Any]],
    progress: bool = False,
    checkpoint: Path | None = None,
) -> list[Row]:
    """Scores every message. With a checkpoint, each finished message is written to it at once and
    a rerun carries on where an interrupted one stopped: a local model takes hours."""
    analyser = Analyser(build_provider(settings), build_embedder(settings), GazetteerGeocoder())
    places = {p.name: (p.lat, p.lng) for p in load_gazetteer()}
    done = saved_rows(checkpoint)
    out: list[Row] = []
    for number, item in enumerate(rows, start=1):
        if item["id"] in done:
            out.append(done[item["id"]])
            continue
        gold = item["labels"]
        started = time.perf_counter()
        error = None
        try:
            result = await analyser.analyse(item["text"])
            e = result.extraction
            row = Row(
                item["id"], item["lang"], item["group"], gold,
                places.get(gold["place"]) if gold["place"] else None,
                list(e.need_types), list(e.vulnerable), e.people_count, e.water_level,
                e.is_spam and e.confidence >= 0.8, result.urgency.value, e.confidence,
                (result.geocode.lat, result.geocode.lng) if result.geocode else None,
                result.embedding, time.perf_counter() - started,
            )  # fmt: skip
        except Exception as problem:  # one bad message must not end a long, paid run
            error = type(problem).__name__
            row = Row(
                item["id"], item["lang"], item["group"], gold, None,
                [], [], None, None, False, "low", 0.0, None, None,
                time.perf_counter() - started, error,
            )  # fmt: skip
        out.append(row)
        if checkpoint is not None:
            with checkpoint.open("a", encoding="utf-8", newline="\n") as handle:
                handle.write(json.dumps(asdict(row), ensure_ascii=False) + "\n")
        if progress and number % 25 == 0:
            print(f"  {number}/{len(rows)}", file=sys.stderr)
    return out


def runs_here(settings: Settings) -> bool:
    """True for the keyword reader, or a model served from this machine: nothing is billed."""
    if settings.llm_provider == "fake":
        return True
    host = urlparse(settings.openai_base_url).hostname
    return settings.llm_provider == "openai" and host in {"127.0.0.1", "localhost", "::1"}


def cost_per_thousand(
    provider: str,
    texts: list[str],
    input_price: float | None,
    output_price: float | None,
) -> float | None:
    """Estimated US dollars for 1,000 messages, or None when the prices were not given.

    Prices are per million tokens and change often, so they are arguments rather than constants.
    The keyword reader calls nobody and costs nothing.
    """
    if provider == "fake":
        return 0.0
    if input_price is None or output_price is None or not texts:
        return None
    fixed = len(system_prompt()) + len(json.dumps(extraction_json_schema()))
    chars = sum(fixed + len(user_content(text, None)) for text in texts) / len(texts)
    per_message = chars / CHARS_PER_TOKEN * input_price + ANSWER_TOKENS * output_price
    return round(per_message * 1000 / 1_000_000, 4)


def check(result: dict[str, Any], baseline: dict[str, Any]) -> list[str]:
    problems = []
    for path in GATED:
        now: Any = result
        before: Any = baseline
        for key in path:
            now, before = now[key], before[key]
        if now < before - TOLERANCE:
            problems.append(f"{'.'.join(path)}: {now:.3f} is below the baseline {before:.3f}")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("--provider", choices=("fake", "anthropic", "openai"), default="fake")
    parser.add_argument("--embedder", choices=("fake", "fastembed", "openai"), default="fake")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--check", action="store_true", help="fail below the committed baseline")
    parser.add_argument(
        "--checkpoint",
        type=Path,
        help="save each message's result here as it finishes, and carry on from it if it exists",
    )
    parser.add_argument("--write-baseline", action="store_true")
    parser.add_argument("--confirm-paid", action="store_true")
    parser.add_argument("--input-price", type=float, help="US$ per million input tokens")
    parser.add_argument("--output-price", type=float, help="US$ per million output tokens")
    args = parser.parse_args()

    settings = Settings(llm_provider=args.provider, embedder=args.embedder)
    paid = not runs_here(settings) or args.embedder == "openai"
    rows = load(args.limit)
    if paid and not args.confirm_paid:
        print(
            f"This would make about {len(rows)} paid API calls. "
            "Run again with --confirm-paid once that is agreed.",
            file=sys.stderr,
        )
        return 2

    scored = asyncio.run(
        run(settings, rows, progress=args.provider != "fake", checkpoint=args.checkpoint)
    )
    result = metrics.summarise(scored, THRESHOLDS)
    result["run"] = {
        "provider": args.provider,
        "model": "keyword rules" if args.provider == "fake" else settings.llm_model,
        "served_from": "this machine" if runs_here(settings) else "a paid API",
        "embedder": args.embedder,
        "limit": args.limit,
        "dataset_messages": len(rows),
    }
    result["cost_per_1000_usd"] = (
        0.0
        if runs_here(settings)
        else cost_per_thousand(
            args.provider, [row["text"] for row in rows], args.input_price, args.output_price
        )
    )

    out = (
        args.out
        or RESULTS
        / f"{args.provider}_{args.embedder}{'_limit' + str(args.limit) if args.limit else ''}.json"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    print(f"{len(rows)} messages -> {out}")
    for path in GATED:
        value: Any = result
        for key in path:
            value = value[key]
        print(f"  {'.'.join(path):28s} {value:.3f}")
    if result["failures"]:
        print(f"  {result['failures']} messages failed")

    if args.write_baseline:
        BASELINE.write_text(
            json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
        )
        print(f"baseline written to {BASELINE}")
    if args.check:
        problems = check(result, json.loads(BASELINE.read_text(encoding="utf-8")))
        for problem in problems:
            print("REGRESSION", problem, file=sys.stderr)
        return 1 if problems else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
