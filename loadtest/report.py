"""Turns loadtest/results/* into charts and a table:  python loadtest/report.py

Reads what run.py saved (the k6 summary and raw points, the log of acknowledged messages, the
queue depth every two seconds, and the database check) and writes
  docs/media/loadtest/<scenario>.svg   one chart per intake scenario
  loadtest/results/<scenario>/numbers.json   the figures docs/results.md quotes
and prints the figures as a Markdown table. Python standard library only.
"""

import csv
import gzip
import json
import re
import statistics
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "loadtest" / "results"
CHARTS = ROOT / "docs" / "media" / "loadtest"
SCENARIOS = ["baseline", "worker-stop", "worker-kill", "postgres-restart", "queue-stop"]
BUCKET = 5  # seconds
SERIES_1 = "#257de0"  # blue: what went in
SERIES_2 = "#f47230"  # orange: what came out

WIDTH, LEFT, RIGHT, PANEL_H, GAP, TOP = 920, 64, 130, 170, 46, 56


def _epoch(stamp: str) -> float:
    cleaned = re.sub(r"(\.\d{6})\d+", r"\1", stamp)
    return datetime.fromisoformat(cleaned).timestamp()


def _percentile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    return ordered[min(int(q * len(ordered)), len(ordered) - 1)]


def load(scenario: str) -> dict:
    folder = RESULTS / scenario
    events = json.loads((folder / "events.json").read_text(encoding="utf-8"))
    verify = json.loads((folder / "verify.json").read_text(encoding="utf-8"))
    summary = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
    t0 = events["k6_start"]

    accepted: dict[int, int] = defaultdict(int)
    for line in (folder / "k6.log").read_text(encoding="utf-8", errors="replace").splitlines():
        if match := re.search(r"ACCEPTED \S+ \S+ \d+ (\d+)", line):
            accepted[int((int(match.group(1)) / 1000 - t0) // BUCKET)] += 1

    processed: dict[int, int] = defaultdict(int)
    for epoch, count in verify["processed_per_5s"].items():
        processed[int((int(epoch) - t0) // BUCKET)] += count

    durations: dict[int, list[float]] = defaultdict(list)
    failures: dict[int, int] = defaultdict(int)
    with gzip.open(folder / "points.json.gz", "rt", encoding="utf-8") as handle:
        for line in handle:
            if '"type":"Point"' not in line or '"http_req' not in line:
                continue
            point = json.loads(line)
            tags = point["data"].get("tags", {})
            if tags.get("kind") != "intake":
                continue
            slot = int((_epoch(point["data"]["time"]) - t0) // BUCKET)
            if point["metric"] == "http_req_duration":
                durations[slot].append(point["data"]["value"])
            elif point["metric"] == "http_req_failed" and point["data"]["value"] == 1:
                failures[slot] += 1

    queue: list[tuple[float, float | None]] = []
    with (folder / "queue.csv").open(encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            depth = None
            if row["waiting"] != "" and row["in_flight"] != "":
                depth = int(row["waiting"]) + int(row["in_flight"])
            queue.append((float(row["epoch"]) - t0, depth))

    return {
        "scenario": scenario,
        "events": events,
        "verify": verify,
        "summary": summary,
        "accepted": accepted,
        "processed": processed,
        "durations": durations,
        "failures": failures,
        "queue": queue,
        "t0": t0,
    }


def numbers(data: dict) -> dict:
    metrics = data["summary"]["metrics"]
    verify = data["verify"]
    events = data["events"]
    chaos = events.get("chaos", {})
    all_ms = [v for values in data["durations"].values() for v in values]
    depths = [d for _, d in data["queue"] if d is not None]
    out = {
        "acknowledged": verify["acknowledged"],
        "lost": verify["lost"],
        "processed": verify["processed"],
        "failed": verify["failed"],
        "still_waiting": verify["still_waiting"],
        "duplicate_requests": verify["duplicate_requests"],
        "redelivered": verify["redelivered"],
        "requests_sent": metrics["http_reqs"]["count"],
        "requests_failed": metrics["http_req_failed"].get("passes", 0),
        "retried": metrics.get("retried", {}).get("count", 0),
        "gave_up": metrics.get("gave_up", {}).get("count", 0),
        "dropped": metrics.get("dropped_iterations", {}).get("count", 0),
        "resent_ok": metrics.get("resent_ok", {}).get("count", 0),
        "resent_wrong": metrics.get("resent_wrong", {}).get("count", 0),
        "p50_ms": round(_percentile(all_ms, 0.5), 1),
        "p95_ms": round(_percentile(all_ms, 0.95), 1),
        "p99_ms": round(_percentile(all_ms, 0.99), 1),
        "max_ms": round(max(all_ms), 1),
        "peak_queue": max(depths, default=0),
        "run_seconds": round(events["k6_end"] - events["k6_start"]),
        "drain_after_last_ack_s": verify["seconds_to_drain_after_last_ack"],
        "last_ack_to_last_request_s": verify["seconds_to_drain_after_last_ack"],
    }
    if "start_epoch" in chaos:
        out["fault_seconds"] = round(chaos["end_epoch"] - chaos["start_epoch"], 1)
        out["drain_after_fault_s"] = round(
            max(verify["last_request_created_epoch"] - chaos["end_epoch"], 0), 1
        )
    peak_rate = max(data["accepted"].values(), default=0) / BUCKET
    out["peak_accepted_per_s"] = round(peak_rate, 1)
    processed_rate = max(data["processed"].values(), default=0) / BUCKET
    out["peak_processed_per_s"] = round(processed_rate, 1)
    return out


# ---- charts -------------------------------------------------------------------------------


def _scale(lo: float, hi: float, a: float, b: float):
    span = (hi - lo) or 1
    return lambda v: a + (v - lo) / span * (b - a)


def _nice_max(value: float) -> float:
    if value <= 0:
        return 1
    magnitude = 10 ** (len(str(int(value))) - 1)
    for step in (1, 2, 2.5, 5, 10):
        if value <= step * magnitude:
            return step * magnitude
    return 10 * magnitude


def _panel(
    top: float, title: str, unit: str, series: list[tuple[str, str, list[tuple[float, float]]]],
    x_max: float, bands: list[tuple[float, float, str, str]], note: str = "",
) -> str:
    plot_w = WIDTH - LEFT - RIGHT
    y_max = _nice_max(max((v for _, _, pts in series for _, v in pts), default=1) * 1.05)
    sx = _scale(0, x_max, LEFT, LEFT + plot_w)
    sy = _scale(0, y_max, top + PANEL_H, top)
    parts = [f'<text x="{LEFT}" y="{top - 12}" class="title">{escape(title)}'
             f'<tspan class="muted"> {escape(unit)}</tspan></text>']
    for index, (start, end, label, kind) in enumerate(bands):
        parts.append(f'<rect x="{sx(start):.1f}" y="{top}" width="{sx(end) - sx(start):.1f}" '
                     f'height="{PANEL_H}" class="band-{kind}"/>')
        if label:  # one line per band, so the names never overprint
            parts.append(f'<text x="{sx(start) + 4:.1f}" y="{top + 12 + 13 * index}" class="small">'
                         f'{escape(label)}</text>')
    for i in range(5):
        value = y_max * i / 4
        y = sy(value)
        parts.append(f'<line x1="{LEFT}" x2="{LEFT + plot_w}" y1="{y:.1f}" y2="{y:.1f}" class="grid"/>')
        label = f"{value:g}" if value < 1000 else f"{value / 1000:g}k"
        parts.append(f'<text x="{LEFT - 8}" y="{y + 4:.1f}" class="axis" text-anchor="end">{label}</text>')
    for minute in range(0, int(x_max // 60) + 1):
        x = sx(minute * 60)
        parts.append(f'<text x="{x:.1f}" y="{top + PANEL_H + 16}" class="axis" '
                     f'text-anchor="middle">{minute} min</text>')
    labels: list[list] = []
    for name, colour, points in series:
        if not points:
            continue
        path = " ".join(f"{'M' if i == 0 else 'L'}{sx(x):.1f},{sy(v):.1f}"
                        for i, (x, v) in enumerate(points))
        parts.append(f'<path d="{path}" fill="none" stroke="{colour}" stroke-width="2" '
                     f'stroke-linejoin="round" stroke-linecap="round"/>')
        end_x, end_v = points[-1]
        labels.append([sy(end_v), name, colour, min(sx(end_x) + 12, WIDTH - 70)])
    labels.sort(key=lambda item: item[0])
    for earlier, later in zip(labels, labels[1:]):  # keep neighbouring names from overprinting
        later[0] = max(later[0], earlier[0] + 16)
    for y, name, colour, label_x in labels:
        parts.append(f'<circle cx="{label_x - 5:.1f}" cy="{y:.1f}" r="4" fill="{colour}"/>')
        parts.append(f'<text x="{label_x + 3:.1f}" y="{y + 4:.1f}" class="direct">'
                     f'{escape(name)}</text>')
    if note:
        parts.append(f'<text x="{LEFT + plot_w}" y="{top - 12}" class="small" '
                     f'text-anchor="end">{escape(note)}</text>')
    return "\n".join(parts)


def chart(data: dict, title: str) -> str:
    t_end = max(
        data["events"]["k6_end"] - data["t0"],
        max((x for x, _ in data["queue"]), default=0),
    )
    x_max = float(-(-int(t_end) // 60) * 60)  # up to a whole minute
    run_end = data["events"]["k6_end"] - data["t0"]
    chaos = data["events"].get("chaos", {})
    bands: list[tuple[float, float, str, str]] = []
    shape_minutes = run_end / 60
    bands.append((0.55 * run_end, 0.75 * run_end, "3x burst", "burst"))
    if "start_epoch" in chaos:
        bands.append((chaos["start_epoch"] - data["t0"], chaos["end_epoch"] - data["t0"],
                      f"fault: {chaos['script'].replace('_', ' ')}", "fault"))

    def rate(buckets: dict[int, int]) -> list[tuple[float, float]]:
        last = max(buckets, default=0)
        return [((i + 0.5) * BUCKET, buckets.get(i, 0) / BUCKET) for i in range(last + 1)]

    latency50 = [((i + 0.5) * BUCKET, statistics.median(v)) for i, v in sorted(data["durations"].items())]
    latency95 = [((i + 0.5) * BUCKET, _percentile(v, 0.95)) for i, v in sorted(data["durations"].items())]
    queue = [(x, d) for x, d in data["queue"] if d is not None and x >= 0]

    panels = [
        _panel(TOP, "Messages per second", "acknowledged by the API vs turned into requests",
               [("accepted", SERIES_1, rate(data["accepted"])),
                ("processed", SERIES_2, rate(data["processed"]))], x_max, bands),
        _panel(TOP + PANEL_H + GAP, "Queue depth", "messages waiting or in flight",
               [("queue", SERIES_1, queue)], x_max, bands),
        _panel(TOP + 2 * (PANEL_H + GAP), "Intake latency", "milliseconds per request, 5 s buckets",
               [("median", SERIES_1, latency50), ("95th pct", SERIES_2, latency95)], x_max, bands),
    ]
    height = TOP + 3 * (PANEL_H + GAP) - 6
    del shape_minutes
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {height}" role="img"
 aria-label="{escape(title)}: messages per second, queue depth and intake latency over time">
<style>
 svg {{ font-family: system-ui, -apple-system, 'Segoe UI', sans-serif; }}
 .bg {{ fill: #ffffff; }}
 .headline {{ font-size: 17px; font-weight: 600; fill: #191919; }}
 .title {{ font-size: 13px; font-weight: 600; fill: #191919; }}
 .muted, .axis, .small {{ fill: #666666; font-size: 11px; font-weight: 400; }}
 .direct {{ font-size: 12px; font-weight: 600; fill: #191919; }}
 .grid {{ stroke: #e6e6e6; stroke-width: 1; }}
 .band-burst {{ fill: #257de0; opacity: 0.07; }}
 .band-fault {{ fill: #ec4647; opacity: 0.12; }}
 @media (prefers-color-scheme: dark) {{
  .bg {{ fill: #191919; }} .headline, .title, .direct {{ fill: #efefef; }}
  .muted, .axis, .small {{ fill: #9c9c9c; }} .grid {{ stroke: #333333; }}
 }}
</style>
<rect class="bg" width="{WIDTH}" height="{height}"/>
<text x="{LEFT}" y="26" class="headline">{escape(title)}</text>
{chr(10).join(panels)}
</svg>
"""


def table(rows: dict[str, dict]) -> str:
    head = ("| Scenario | Acknowledged | Lost | Processed | Failed | Redelivered | Retried by client | "
            "p95 intake | Peak queue | Drained after |\n|---|---|---|---|---|---|---|---|---|---|\n")
    lines = []
    for name, n in rows.items():
        drained = n.get("drain_after_fault_s", n["drain_after_last_ack_s"])
        basis = "fault end" if "drain_after_fault_s" in n else "last message"
        lines.append(
            f"| {name} | {n['acknowledged']} | {n['lost']} | {n['processed']} | {n['failed']} | "
            f"{n['redelivered']} | {n['retried']} | {n['p95_ms']} ms | {n['peak_queue']} | "
            f"{drained} s after {basis} |"
        )
    return head + "\n".join(lines)


def main() -> None:
    CHARTS.mkdir(parents=True, exist_ok=True)
    titles = {
        "baseline": "Flood spike: 10,000 messages in 10 minutes, 3x burst",
        "worker-stop": "Chaos: worker stopped for 60 s during the burst",
        "worker-kill": "Chaos: worker killed (SIGKILL) mid-message during the burst",
        "postgres-restart": "Chaos: Postgres restarted during the burst",
        "queue-stop": "Chaos: queue stopped for 60 s during the burst",
    }
    rows = {}
    for scenario in SCENARIOS:
        if not (RESULTS / scenario / "verify.json").exists():
            continue
        data = load(scenario)
        figures = numbers(data)
        rows[scenario] = figures
        (RESULTS / scenario / "numbers.json").write_text(json.dumps(figures, indent=2), encoding="utf-8")
        (CHARTS / f"{scenario}.svg").write_text(chart(data, titles[scenario]), encoding="utf-8")
        print(f"{scenario}: chart and numbers written")
    print()
    print(table(rows))
    print()
    print(json.dumps(rows, indent=2))


if __name__ == "__main__":
    main()
