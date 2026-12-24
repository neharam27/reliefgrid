"""Turns the JSON results into docs/ai-eval.md and the charts beside it.

uv run python -m ai.eval.report
"""

import json
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap

from ai.eval.metrics import LEVELS

HERE = Path(__file__).parent
ROOT = HERE.parents[2]
MEDIA = ROOT / "docs" / "media"
DOC = ROOT / "docs" / "ai-eval.md"
RESULTS = HERE / "results"

INK, MUTED, GRID = "#191919", "#666666", "#efefef"
SERIES = ("#257de0", "#f47230", "#00b894")  # blue, orange, aqua in the chart palette's order
RAMP = LinearSegmentedColormap.from_list("blue", ["#ffffff", "#84b9f3", "#257de0", "#0e3d7e"])

FIELDS = (
    ("Needs found", ("need_types", "f1")),
    ("Vulnerable people", ("vulnerable", "f1")),
    ("Spam", ("spam", "f1")),
    ("People count", ("people_count_accuracy",)),
    ("Water level", ("water_level_accuracy",)),
    ("Location", ("location_accuracy",)),
    ("Urgency", ("urgency_accuracy",)),
    ("Critical recall", ("critical_recall",)),
    ("Duplicates (pair F1)", ("duplicates", "f1")),
)


def pick(result: dict[str, Any], path: tuple[str, ...]) -> float:
    value: Any = result
    for key in path:
        value = value[key]
    return float(value)


def style(ax: Any) -> None:
    ax.set_facecolor("white")
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(colors=MUTED, length=0, labelsize=9)
    ax.grid(axis="x", color=GRID, linewidth=1)
    ax.set_axisbelow(True)


def label_of(result: dict[str, Any]) -> str:
    run = result["run"]
    reader = "keyword rules" if run["provider"] == "fake" else run.get("model", run["provider"])
    return f"{reader} + {run['embedder']} embeddings"


def fields_chart(results: list[dict[str, Any]]) -> None:
    fig, ax = plt.subplots(figsize=(8, 4.6), dpi=160)
    height = 0.7 / len(results)
    for index, result in enumerate(results):
        ys = [i + (index - (len(results) - 1) / 2) * height for i in range(len(FIELDS))]
        values = [pick(result, path) for _, path in FIELDS]
        ax.barh(ys, values, height=height * 0.85, color=SERIES[index], label=label_of(result))
        for y, value in zip(ys, values, strict=True):
            ax.text(value + 0.01, y, f"{value:.2f}", va="center", fontsize=8, color=INK)
    ax.set_yticks(range(len(FIELDS)), [name for name, _ in FIELDS], color=INK, fontsize=9)
    ax.invert_yaxis()
    ax.set_xlim(0, 1.08)
    style(ax)
    if len(results) > 1:
        ax.legend(
            frameon=False,
            fontsize=8,
            labelcolor=MUTED,
            loc="upper center",
            bbox_to_anchor=(0.5, -0.06),
            ncol=len(results),
        )
    ax.set_title(
        "How well each part reads a message (higher is better)", loc="left", color=INK, fontsize=11
    )
    fig.tight_layout()
    fig.savefig(MEDIA / "ai-eval-fields.png", facecolor="white")
    plt.close(fig)


def urgency_chart(result: dict[str, Any]) -> None:
    grid = result["urgency_confusion"]
    fig, ax = plt.subplots(figsize=(5.2, 4.4), dpi=160)
    ax.imshow(grid, cmap=RAMP, vmin=0)
    peak = max(max(row) for row in grid) or 1
    for i, row in enumerate(grid):
        for j, count in enumerate(row):
            ax.text(j, i, str(count), ha="center", va="center", fontsize=10,
                    color="white" if count > peak * 0.45 else INK)  # fmt: skip
    ax.set_xticks(range(len(LEVELS)), LEVELS, color=MUTED, fontsize=9)
    ax.set_yticks(range(len(LEVELS)), LEVELS, color=MUTED, fontsize=9)
    ax.set_xlabel("What the pipeline said", color=MUTED, fontsize=9)
    ax.set_ylabel("What it should be", color=MUTED, fontsize=9)
    ax.tick_params(length=0)
    for side in ax.spines.values():
        side.set_visible(False)
    ax.set_title("Urgency: below the diagonal is under-triage", loc="left", color=INK, fontsize=11)
    fig.tight_layout()
    fig.savefig(MEDIA / "ai-eval-urgency.png", facecolor="white")
    plt.close(fig)


def calibration_chart(result: dict[str, Any]) -> None:
    cal = result["calibration"]
    names = [
        f"{lo:.2f}-{min(hi, 1.0):.2f}"
        for lo, hi in zip(cal["edges"], cal["edges"][1:], strict=False)
    ]
    fig, ax = plt.subplots(figsize=(6, 3.6), dpi=160)
    ax.bar(names, cal["correct"], color=SERIES[0], width=0.55)
    for i, (value, count) in enumerate(zip(cal["correct"], cal["count"], strict=True)):
        ax.text(i, value + 0.02, f"{value:.0%}  (n={count})", ha="center", fontsize=8, color=INK)
    ax.set_ylim(0, 1.15)
    ax.set_xlabel("Confidence the pipeline reported", color=MUTED, fontsize=9)
    ax.set_ylabel("Messages with every need right", color=MUTED, fontsize=9)
    style(ax)
    ax.grid(axis="y", color=GRID, linewidth=1)
    ax.grid(axis="x", visible=False)
    ax.set_title("Is a confident answer more often right?", loc="left", color=INK, fontsize=11)
    fig.tight_layout()
    fig.savefig(MEDIA / "ai-eval-calibration.png", facecolor="white")
    plt.close(fig)


def dedup_chart(results: list[dict[str, Any]]) -> None:
    fig, ax = plt.subplots(figsize=(6.8, 4.0), dpi=160)
    for index, result in enumerate(results):
        sweep = result["duplicate_sweep"]
        ax.plot(
            [t["threshold"] for t in sweep],
            [t["f1"] for t in sweep],
            color=SERIES[index],
            linewidth=2,
            marker="o",
            markersize=5,
            markeredgecolor="white",
            markeredgewidth=1.5,
            label=label_of(result),
        )
    in_use = results[-1]["duplicates"]["threshold"]
    ax.axvline(in_use, color=MUTED, linewidth=1, linestyle=(0, (4, 3)))
    ax.text(in_use - 0.004, 0.97, "in use", ha="right", color=MUTED, fontsize=8)
    xs = [t["threshold"] for t in results[-1]["duplicate_sweep"]]
    ax.set_xlim(min(xs) - 0.01, max(xs) + 0.01)
    ax.set_ylim(0, 1.05)
    ax.set_xlabel(
        "Similarity needed to call two reports the same incident", color=MUTED, fontsize=9
    )
    ax.set_ylabel("F1 (higher is better)", color=MUTED, fontsize=9)
    style(ax)
    ax.grid(axis="y", color=GRID, linewidth=1)
    ax.grid(axis="x", visible=False)
    ax.legend(
        frameon=False,
        fontsize=8,
        labelcolor=MUTED,
        loc="upper center",
        bbox_to_anchor=(0.5, -0.2),
        ncol=min(len(results), 2),
    )
    ax.set_title(
        "Duplicate detection at each cut-off, by reader and embedder",
        loc="left",
        color=INK,
        fontsize=11,
    )
    fig.tight_layout()
    fig.savefig(MEDIA / "ai-eval-dedup.png", facecolor="white")
    plt.close(fig)


def table(rows: list[tuple[str, ...]], header: tuple[str, ...]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join(" --- " for _ in header) + "|"]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    return "\n".join(lines)


def cost_label(cost: float | None) -> str:
    if cost is None:
        return "not estimated"
    return "free" if cost == 0 else f"US${cost:.2f}"


MODEL_NOTE = """Two cautions about the columns. The keyword rules were written while looking at this
set, so their scores are the best they will ever look. And the model's first run, which left every
field except three optional in the schema, found almost nothing (needs F1 0.04 on 50 messages): a
small model told only to fit the schema leaves optional fields out. Listing every field as required
fixed it. That first run is kept in `results/history/`. A column that says "fake embeddings" scores
duplicates by the words in each reader's summary, not their meaning, which is why the model scores
0.02 there. What is embedded is the reader's English summary and the place, not the raw message.

"""


def sample_runs() -> list[dict[str, Any]]:
    """The runs on a slice of the set (`--limit`), keyword rules first, for like-for-like tables."""
    runs = [
        json.loads(path.read_text(encoding="utf-8"))
        for path in sorted(RESULTS.glob("*_limit*.json"))
    ]
    return sorted(runs, key=lambda r: (r["run"]["provider"] != "fake", r["run"]["provider"]))


def model_name(result: dict[str, Any]) -> str:
    run = result["run"]
    return "keyword rules" if run["provider"] == "fake" else str(run.get("model", run["provider"]))


def sample_section(runs: list[dict[str, Any]]) -> str:
    """A table of every run on the same slice, if a language model was one of them."""
    same = [r for r in runs if r["run"]["limit"] == runs[0]["run"]["limit"]] if runs else []
    if not any(r["run"]["provider"] != "fake" for r in same):
        return ""
    count = same[0]["messages"]
    columns = [
        f"{model_name(r)} ({r['run'].get('served_from', 'this machine')})"
        if r["run"]["provider"] != "fake"
        else model_name(r)
        for r in same
    ]
    scores = table(
        [(name, *[f"{pick(r, path):.3f}" for r in same]) for name, path in FIELDS],
        ("Score", *columns),
    )
    speed = table(
        [
            (
                column,
                f"{r['median_seconds']:.1f} s",
                f"{r['p95_seconds']:.1f} s",
                str(r["failures"]),
            )
            for column, r in zip(columns, same, strict=True)
        ],
        ("Reader", "Median per message", "95th percentile", "Messages that failed"),
    )
    return f"""### A language model on a sample

The same {count} messages (a fixed slice of the set), read two ways. The model's own run is in
`results/`, and the details of how it was run are in [results.md](results.md). The duplicate score
uses the fake embedder in every column, so it does not measure the model: it compares the
summaries each reader wrote, which is why it is 1.000 for one and 0.000 for the other.

{scores}

{speed}

Two cautions. The keyword rules were written while looking at this set, so their scores are
the best they will ever look. And the model's first run, which left every field except three
optional in the schema, found almost nothing (needs F1 0.04): a small model told only to fit
the schema leaves optional fields out. Listing every field as required fixed it. That first run is
kept in `results/history/`.
"""


def write_document(results: list[dict[str, Any]]) -> None:
    main = results[-1]  # the last run sorts as the most capable one
    headline = table(
        [(name, *[f"{pick(r, path):.3f}" for r in results]) for name, path in FIELDS],
        ("Score", *[label_of(r) for r in results]),
    )
    by_need = table(
        [
            (
                need,
                f"{s['precision']:.2f}",
                f"{s['recall']:.2f}",
                f"{s['f1']:.2f}",
                str(int(s["support"])),
            )
            for need, s in main["need_types_by_type"].items()
        ],
        ("Need", "Precision", "Recall", "F1", "Labelled"),
    )
    by_language = table(
        [
            (lang, str(s["messages"]), f"{s['need_types_f1']:.2f}", f"{s['location_accuracy']:.2f}")
            for lang, s in main["by_language"].items()
        ],
        ("Language", "Messages", "Needs F1", "Location accuracy"),
    )
    counts = main["language_counts"]
    run = main["run"]
    speed_and_cost = table(
        [
            (
                label_of(r),
                f"{r['median_seconds'] * 1000:.0f} ms",
                f"{r['p95_seconds'] * 1000:.0f} ms",
                cost_label(r.get("cost_per_1000_usd")),
            )
            for r in results
        ],
        ("Run", "Median per message", "95th percentile", "Cost per 1,000 messages"),
    )
    duplicate_table = table(
        [
            (
                label_of(r),
                f"{r['duplicates']['precision']:.2f}",
                f"{r['duplicates']['recall']:.2f}",
                f"{r['duplicates']['f1']:.3f}",
                f"{max(r['duplicate_sweep'], key=lambda t: t['f1'])['f1']:.3f} "
                f"(at {max(r['duplicate_sweep'], key=lambda t: t['f1'])['threshold']:.2f})",
            )
            for r in results
        ],
        ("Run", "Precision", "Recall", "F1 at 0.90", "Best F1 on any cut-off scored"),
    )
    has_model = any(r["run"]["provider"] != "fake" for r in results)
    # With a language model scored on every message, the slice comparison is redundant.
    sample = "" if has_model else sample_section(sample_runs())
    model_note = MODEL_NOTE if has_model else ""
    DOC.write_text(
        f"""# AI evaluation

*Written by `backend/ai/eval/report.py` from `backend/ai/eval/results/*.json`. Do not edit by hand.*

Every message in `backend/ai/eval/dataset.jsonl` has the answer a careful person would give:
the place, the needs, who is vulnerable, how many people, the water level and whether it is spam.
`run_eval.py` sends each message through the real pipeline (extract, locate, embed, score) and
compares. Nothing here touches the database.

## Results

Latest run shown in the charts: **{label_of(main)}**, {main["messages"]} messages.

{headline}

![Scores by field](media/ai-eval-fields.png)

{model_note}{sample}
### Urgency

Urgency is never the model's decision. It comes from ten fixed rules (`ai/urgency_rules.py`) applied
to what was extracted, so a missed need or vulnerable person is what lowers it.
Under-triage (the pipeline said less urgent than it should be) happened in
**{main["urgency_under_triage_rate"]:.1%}** of real requests.

![Urgency confusion](media/ai-eval-urgency.png)

### Needs, one at a time

{by_need}

### By language

{by_language}

### Confidence

![Calibration](media/ai-eval-calibration.png)

### Duplicates

Two reports count as one incident when they are within 500 m and their summaries are at least as
similar as the cut-off. Every message in this set names a neighbourhood and has no map pin, and a
neighbourhood puts every report at one point, so the cut-off scored is the stricter one the
pipeline applies to such reports ({main["duplicates"]["threshold"]:.2f}). Two map pins need only
0.85, and one caller's own repeats too; this set has neither, so those are not measured here.
Scored on every pair of generated messages
({main["duplicates"]["gold_pairs"]} pairs really are the same incident).

{duplicate_table}

The last column picks the best cut-off after seeing these answers, so it flatters every run alike.

![Duplicate cut-off](media/ai-eval-dedup.png)

### Speed and cost

{speed_and_cost}

Time is for extract, locate, embed and score, without the queue or database. The cost is an
estimate from the prompt's length (4 characters a token, 200 tokens an answer) at the prices passed
to `run_eval` as `--input-price` and `--output-price`.

## The data

{main["messages"]} messages: {counts.get("en", 0)} English, {counts.get("tanglish", 0)} Tanglish,
{counts.get("ta", 0)} Tamil script. About 11% are spam or chain messages. 46 incidents are told
two to four times in different words and languages.

- **Seeds** (`seeds.py`): 67 messages written one at a time to be difficult, among them paraphrases that
  share no words with the keyword baseline, a request that is really a thank-you, two places in one
  message, injection attempts, and messages with no place.
- **Generated** (`generate.py`): templates filled from fixed parameters, so each label is known
  from how the message was made. Different incidents never share place, needs and who is there,
  so a "duplicate" label is never a coin toss.
- A random sample of 60 generated messages was checked against its labels by the AI coding assistant
  that built the set. It found one ambiguous phrase (an elderly person who "cannot walk", not labelled
  as disabled), which was reworded. **No person has reviewed the labels**, and the seeds were written
  by the same assistant, so treat the set as synthetic and unreviewed.

## Read this before trusting a number

- **The fake provider is not a language model.** It is keyword rules that make CI and the demo work
  without a key. Its spam rules and phrasing were written while looking at this dataset, so its
  scores here are a regression guard, not a claim about quality.
  `baseline_fake.json` fails the build if a score drops by more than 0.02.
- The generated messages are cleaner than real ones. Real messages have typos, mixed scripts and
  half sentences that templates do not produce, so expect lower scores on real traffic.
- The fake embedder hashes character trigrams. It cannot tell two incidents in one street apart as well
  as a real embedding model, so its duplicate precision is low. Run with `--embedder fastembed`
  for the number that matters.
- Only one language model has been scored, and only on a slice (see above). Anthropic's own API
  was not: it needs paid credits. The real embedding model (fastembed) was not run either.

## Reproduce

```powershell
cd backend
uv run python -m ai.eval.generate                 # rebuild dataset.jsonl (deterministic)
uv run python -m ai.eval.run_eval --provider {run["provider"]} --embedder {run["embedder"]}
uv run python -m ai.eval.report                   # this page and the charts
uv run python -m ai.eval.run_eval --limit 50 --check   # what CI runs
```

A run with `--provider anthropic` or `openai` makes one paid call per message and refuses to start
without `--confirm-paid`.
""",
        encoding="utf-8",
        newline="\n",
    )


def main() -> None:
    MEDIA.mkdir(parents=True, exist_ok=True)
    results = [
        json.loads(path.read_text(encoding="utf-8"))
        for path in sorted(RESULTS.glob("*.json"))
        if "_limit" not in path.name
    ]
    if not results:
        raise SystemExit("No results yet: run ai.eval.run_eval first.")
    main_result = results[-1]
    fields_chart(results)
    urgency_chart(main_result)
    calibration_chart(main_result)
    dedup_chart(results)
    write_document(results)
    print(f"wrote {DOC} and 4 charts in {MEDIA}")


if __name__ == "__main__":
    main()
