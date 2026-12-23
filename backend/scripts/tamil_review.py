"""Hand the Tamil text to a Tamil speaker, and take their corrections back.

    uv run python -m scripts.tamil_review export
    uv run python -m scripts.tamil_review apply <returned-sheet.csv>

`export` writes two sheets to `docs/review/`, as UTF-8 with a byte-order mark so that Excel shows
Tamil correctly (Google Sheets opens them too):

- `tamil-ui.csv`: every screen string, English beside Tamil, the ones people read in a hurry first.
- `tamil-messages.csv`: the Tamil reports in the evaluation set, to say whether a person would
  write them that way.

`apply` reads a returned `tamil-ui.csv`, and for each row with a `suggested_tamil` it replaces the
string in `frontend/src/locales/ta.json`. If any suggestion is invalid (unknown key, empty, a
`{{placeholder}}` lost or invented) nothing is changed and every problem is listed. The message
sheet is never applied: changing the evaluation messages means scoring them again.
"""

import argparse
import csv
import json
import re
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
LOCALES = ROOT / "frontend" / "src" / "locales"
OUT = ROOT / "docs" / "review"
DATASET = ROOT / "backend" / "ai" / "eval" / "dataset.jsonl"

# Read in a hurry, or by someone in danger: a wrong word here costs the most.
HIGH = {
    "urgency", "status", "need", "vulnerable", "water", "report", "track", "landing",
    "urgencyRules", "refused", "errors", "sync", "task", "nearby", "mine", "status_page",
}  # fmt: skip
# Seen only by coordinators and admins, who can read the English beside it.
LOW = {"admin", "sim", "replay", "stats", "cluster", "shortcuts", "palette", "layers"}

UI_COLUMNS = [
    "priority", "key", "english", "tamil", "question_for_you", "keep_these",
    "ok_yes_or_no", "suggested_tamil", "comment",
]  # fmt: skip
MESSAGE_COLUMNS = [
    "id", "tamil_message", "place", "needs", "vulnerable", "natural_yes_or_no", "better_tamil",
    "comment",
]  # fmt: skip


def _same(*keys: str, note: str) -> dict[str, str]:
    return dict.fromkeys(keys, note)


# Questions a consistency check of the Tamil raised and that only a Tamil speaker can answer.
# The check found nothing to fix on its own: the main terms are used the same way everywhere and no
# informal "you" forms appear. These are places where the wording itself is in doubt.
QUESTIONS: dict[str, str] = {
    **_same(
        "urgency.high",
        "drawer.label.urgency",
        "requests.urgency",
        note="The level 'High' and the heading 'Urgency' are the same word (அவசரம்), so a column "
        "headed அவசரம் can show the value அவசரம். Is there a better word for one of them?",
    ),
    **_same(
        "urgency.medium",
        "urgency.low",
        note="Are நடுத்தரம் and குறைவு natural for 'Medium' and 'Low' urgency? குறைவு can also "
        "mean 'shortage'.",
    ),
    **_same(
        "review.request",
        "cluster.report",
        "report.send",
        note="கோரிக்கை is used for both 'request' (the stored record) and 'report' (what a person "
        "sends): 33 strings. Is one word right for both, or should they differ?",
    ),
    **_same(
        "common.dismiss",
        "camp.removeConfirm",
        note="Both are நீக்கு, but 'Dismiss' closes a notice and 'Remove' deletes something. "
        "Should they differ?",
    ),
    **_same(
        "common.tryAgain",
        "admin.retry",
        note="'Try again' is written two ways: polite மீண்டும் முயற்சிக்கவும் and the noun "
        "மீண்டும் முயற்சி. Which one?",
    ),
    **_same(
        "report.send",
        "report.continue",
        "task.call",
        "common.save",
        "common.close",
        note="Most buttons are bare commands (அனுப்பு, சேமி, மூடு), which is common on Tamil "
        "buttons, but four strings elsewhere use the polite form (…ங்கள்). Should buttons the "
        "public sees, like this one, be polite? Or is bare right for every button?",
    ),
    **_same(
        "landing.tryTitle",
        "drawer.chooseVolunteer",
        "replay.watch",
        note="This one uses the polite form (…ங்கள்) while most buttons are bare commands. "
        "Which register should the app use throughout?",
    ),
    **_same(
        "water.ankle",
        "water.knee",
        note="Written in two words (கணுக்கால் அளவு), but waist and chest are one word "
        "(இடுப்பளவு, மார்பளவு). Which spelling?",
    ),
    "task.directions": "வழி alone for 'Directions' (to the place): is it clear, or is another "
    "word better?",
    **_same(
        "need.water",
        "evidence.water",
        "task.waterLabel",
        note="The need is குடிநீர் (drinking water) but the same word elsewhere is தண்ணீர் "
        "(water). Intended: the need is drinking water. Is that right?",
    ),
    **_same(
        "explain.location",
        "drawer.place",
        "evidence.place",
        "task.where",
        note="Location, Place and Where are all இடம். Fine, or should any differ?",
    ),
    **_same(
        "stats.chart",
        "coord.map",
        note="'Chart' and 'Map' are both வரைபடம். Is that clear, or is there a better word for "
        "chart?",
    ),
    **_same(
        "landing.steps.ai.title",
        "explain.title",
        note="'AI' is written in English letters, with Tamil endings (AI-க்கு). Would readers "
        "understand it, or should it be செயற்கை நுண்ணறிவு?",
    ),
    "task.claim": "'Claim this task' became ஏற்றுக்கொள் ('accept'). The meaning is 'take this "
    "job so nobody else does'. Is 'accept' clear enough?",
    **_same(
        "admin.state",
        "admin.system",
        note="State and Status are both நிலை; System and Organisation are both அமைப்பு. "
        "(Admin screens only.)",
    ),
}

PLACEHOLDER = re.compile(r"\{\{[^}]+\}\}")


def flatten(tree: dict[str, Any], prefix: str = "") -> Iterator[tuple[str, str]]:
    for key, value in tree.items():
        if isinstance(value, dict):
            yield from flatten(value, f"{prefix}{key}.")
        else:
            yield f"{prefix}{key}", str(value)


def priority(key: str) -> str:
    group = key.split(".")[0]
    return "1-high" if group in HIGH else "3-low" if group in LOW else "2-medium"


def placeholders(text: str) -> list[str]:
    return sorted(m.replace(" ", "") for m in PLACEHOLDER.findall(text))


def load(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def ui_rows(locales: Path | None = None) -> list[dict[str, str]]:
    locales = locales or LOCALES
    english = dict(flatten(load(locales / "en.json")))
    tamil = dict(flatten(load(locales / "ta.json")))
    rows = [
        {
            "priority": priority(key),
            "key": key,
            "english": text,
            "tamil": tamil[key],
            "question_for_you": QUESTIONS.get(key, ""),
            "keep_these": " ".join(placeholders(text)),
            "ok_yes_or_no": "",
            "suggested_tamil": "",
            "comment": "",
        }
        for key, text in english.items()
    ]
    return sorted(rows, key=lambda row: row["priority"])  # stable: file order within a priority


def message_rows(dataset: Path | None = None) -> list[dict[str, str]]:
    rows = []
    for line in (dataset or DATASET).read_text(encoding="utf-8").splitlines():
        item = json.loads(line)
        if item["lang"] != "ta":
            continue
        labels = item["labels"]
        rows.append(
            {
                "id": item["id"],
                "tamil_message": item["text"],
                "place": labels.get("place") or "",
                "needs": ", ".join(labels.get("need_types") or []),
                "vulnerable": ", ".join(labels.get("vulnerable") or []),
                "natural_yes_or_no": "",
                "better_tamil": "",
                "comment": "",
            }
        )
    return rows


def write_sheet(path: Path, columns: list[str], rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def export(
    out: Path | None = None, locales: Path | None = None, dataset: Path | None = None
) -> tuple[int, int]:
    out = out or OUT
    ui, messages = ui_rows(locales), message_rows(dataset)
    write_sheet(out / "tamil-ui.csv", UI_COLUMNS, ui)
    write_sheet(out / "tamil-messages.csv", MESSAGE_COLUMNS, messages)
    return len(ui), len(messages)


def problems_with(row: dict[str, str], english: dict[str, str]) -> str | None:
    key, suggestion = row["key"], row["suggested_tamil"].strip()
    if key not in english:
        return f"{key}: no such key"
    if placeholders(suggestion) != placeholders(english[key]):
        want = " ".join(placeholders(english[key])) or "none"
        return f"{key}: placeholders must be exactly: {want}"
    return None


def apply(sheet: Path, locales: Path | None = None) -> tuple[list[str], int, int]:
    """Returns (problems, changed, flagged). Nothing is written if there is any problem."""
    locales = locales or LOCALES
    english = dict(flatten(load(locales / "en.json")))
    tamil_tree = load(locales / "ta.json")
    current = dict(flatten(tamil_tree))
    with sheet.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    missing = [name for name in ("key", "suggested_tamil") if rows and name not in rows[0]]
    if missing:
        return [f"the sheet has no column named {', '.join(missing)}"], 0, 0

    changes: dict[str, str] = {}
    problems: list[str] = []
    flagged = 0
    for row in rows:
        suggestion = row["suggested_tamil"].strip()
        if not suggestion:
            flagged += row.get("ok_yes_or_no", "").strip().lower() in {"no", "n"}
            continue
        if problem := problems_with(row, english):
            problems.append(problem)
        elif suggestion != current[row["key"]]:
            changes[row["key"]] = suggestion
    if problems or not changes:
        return problems, 0, flagged

    for key, text in changes.items():
        node = tamil_tree
        *path, leaf = key.split(".")
        for part in path:
            node = node[part]
        node[leaf] = text
    (locales / "ta.json").write_text(
        json.dumps(tamil_tree, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return [], len(changes), flagged


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0] if __doc__ else None)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("export", help="write the review sheets to docs/review/")
    applying = commands.add_parser("apply", help="take a reviewer's corrections into ta.json")
    applying.add_argument("sheet", type=Path)
    args = parser.parse_args(argv)

    if args.command == "export":
        ui, messages = export()
        print(f"wrote {ui} screen strings and {messages} Tamil messages to {OUT}")
        return 0
    problems, changed, flagged = apply(args.sheet)
    for problem in problems:
        print(f"  {problem}", file=sys.stderr)
    if problems:
        print(f"{len(problems)} problem(s); ta.json was not changed", file=sys.stderr)
        return 1
    print(f"changed {changed} string(s) in ta.json; {flagged} marked 'no' with no suggestion")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
