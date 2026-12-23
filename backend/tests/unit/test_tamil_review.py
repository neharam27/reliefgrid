"""The Tamil review sheet: what goes out, and that a reviewer's corrections come back safely."""

import csv
import json
from pathlib import Path

import pytest

from scripts import tamil_review as review

EN = {
    "urgency": {"critical": "Critical"},
    "report": {"people_one": "{{count}} person", "people_other": "{{count}} people"},
    "admin": {"title": "Admin"},
    "camp": {"left": "{{name}} has {{n}} beds left"},
}
TA = {
    "urgency": {"critical": "மிகவும் அவசரம்"},
    "report": {"people_one": "{{count}} நபர்", "people_other": "{{count}} பேர்"},
    "admin": {"title": "நிர்வாகம்"},
    "camp": {"left": "{{name}} இல் {{n}} படுக்கைகள்"},
}


@pytest.fixture
def locales(tmp_path: Path) -> Path:
    folder = tmp_path / "locales"
    folder.mkdir()
    (folder / "en.json").write_text(json.dumps(EN), encoding="utf-8")
    (folder / "ta.json").write_text(
        json.dumps(TA, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return folder


def read(sheet: Path) -> list[dict[str, str]]:
    with sheet.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def returned(tmp_path: Path, locales: Path, suggestions: dict[str, str], ok: str = "") -> Path:
    """A reviewer's sheet: the exported one with some suggestions filled in."""
    rows = review.ui_rows(locales)
    for row in rows:
        row["suggested_tamil"] = suggestions.get(row["key"], "")
        row["ok_yes_or_no"] = ok if row["key"] not in suggestions else ""
    sheet = tmp_path / "returned.csv"
    review.write_sheet(sheet, review.UI_COLUMNS, rows)
    return sheet


def test_the_sheet_has_every_string_with_the_urgent_ones_first(locales: Path) -> None:
    rows = review.ui_rows(locales)

    assert [r["key"] for r in rows] == [
        "urgency.critical",
        "report.people_one",
        "report.people_other",
        "camp.left",
        "admin.title",
    ]
    assert [r["priority"] for r in rows] == ["1-high"] * 3 + ["2-medium", "3-low"]
    camp = rows[3]
    assert (camp["english"], camp["tamil"]) == (
        "{{name}} has {{n}} beds left",
        "{{name}} இல் {{n}} படுக்கைகள்",
    )
    assert camp["keep_these"] == "{{name}} {{n}}"


def test_export_writes_tamil_that_excel_can_open(locales: Path, tmp_path: Path) -> None:
    dataset = tmp_path / "dataset.jsonl"
    dataset.write_text(
        "\n".join(
            json.dumps(item, ensure_ascii=False)
            for item in [
                {"id": "a", "lang": "en", "text": "help", "labels": {}},
                {
                    "id": "b",
                    "lang": "ta",
                    "text": "முடிச்சூர் வெள்ளம்",
                    "labels": {
                        "place": "Mudichur",
                        "need_types": ["rescue", "food"],
                        "vulnerable": [],
                    },
                },
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    out = tmp_path / "out"

    ui, messages = review.export(out, locales, dataset)

    assert (ui, messages) == (5, 1)
    assert (out / "tamil-ui.csv").read_bytes().startswith(b"\xef\xbb\xbf")  # BOM: Excel reads UTF-8
    [message] = read(out / "tamil-messages.csv")
    assert message["tamil_message"] == "முடிச்சூர் வெள்ளம்"
    assert (message["place"], message["needs"]) == ("Mudichur", "rescue, food")  # English beside it


def test_a_suggestion_replaces_the_string_and_nothing_else(locales: Path, tmp_path: Path) -> None:
    before = (locales / "ta.json").read_text(encoding="utf-8")
    sheet = returned(tmp_path, locales, {"urgency.critical": "மிக அவசரம்"})

    problems, changed, flagged = review.apply(sheet, locales)

    assert (problems, changed, flagged) == ([], 1, 0)
    after = json.loads((locales / "ta.json").read_text(encoding="utf-8"))
    assert after["urgency"]["critical"] == "மிக அவசரம்"
    assert after["report"] == TA["report"]  # untouched
    # Only that one line differs, and the file keeps its layout.
    diff = [
        a
        for a, b in zip(
            before.splitlines(),
            (locales / "ta.json").read_text(encoding="utf-8").splitlines(),
            strict=True,
        )
        if a != b
    ]
    assert diff == ['    "critical": "மிகவும் அவசரம்"']


def test_a_suggestion_that_loses_or_invents_a_placeholder_changes_nothing(
    locales: Path, tmp_path: Path
) -> None:
    before = (locales / "ta.json").read_bytes()
    sheet = returned(
        tmp_path,
        locales,
        {
            "urgency.critical": "மிக அவசரம்",  # fine, but must not be applied alone
            "camp.left": "{{name}} இல் படுக்கைகள்",  # lost {{n}}
            "report.people_other": "{{total}} பேர்",  # invented a name
        },
    )

    problems, changed, _ = review.apply(sheet, locales)

    assert changed == 0
    assert len(problems) == 2
    assert "camp.left: placeholders must be exactly: {{name}} {{n}}" in problems
    assert (locales / "ta.json").read_bytes() == before


def test_an_unknown_key_is_refused(locales: Path, tmp_path: Path) -> None:
    sheet = tmp_path / "bad.csv"
    review.write_sheet(
        sheet,
        review.UI_COLUMNS,
        [{**dict.fromkeys(review.UI_COLUMNS, ""), "key": "nope.nothing", "suggested_tamil": "x"}],
    )

    problems, changed, _ = review.apply(sheet, locales)

    assert (problems, changed) == (["nope.nothing: no such key"], 0)


def test_rows_marked_no_without_a_suggestion_are_counted_not_applied(
    locales: Path, tmp_path: Path
) -> None:
    sheet = returned(tmp_path, locales, {}, ok="no")

    problems, changed, flagged = review.apply(sheet, locales)

    assert (problems, changed, flagged) == ([], 0, 5)


def test_a_sheet_without_the_expected_columns_is_refused(locales: Path, tmp_path: Path) -> None:
    sheet = tmp_path / "odd.csv"
    sheet.write_text("name,value\nx,y\n", encoding="utf-8")

    problems, changed, _ = review.apply(sheet, locales)

    assert changed == 0
    assert "no column named key, suggested_tamil" in problems[0]


def test_the_real_tamil_file_round_trips_unchanged() -> None:
    """If this fails, `apply` would rewrite the whole file, not just the corrected lines."""
    path = review.LOCALES / "ta.json"
    if not path.exists():  # pragma: no cover - backend checked out alone
        pytest.skip("no frontend directory")
    text = path.read_text(encoding="utf-8")
    assert json.dumps(json.loads(text), ensure_ascii=False, indent=2) + "\n" == text


def test_main_exports_applies_and_reports_problems(
    locales: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    dataset = tmp_path / "d.jsonl"
    dataset.write_text("", encoding="utf-8")
    monkeypatch.setattr(review, "LOCALES", locales)
    monkeypatch.setattr(review, "OUT", tmp_path / "out")
    monkeypatch.setattr(review, "DATASET", dataset)

    assert review.main(["export"]) == 0
    assert "wrote 5 screen strings and 0 Tamil messages" in capsys.readouterr().out

    good = returned(tmp_path, locales, {"urgency.critical": "மிக அவசரம்"})
    assert review.main(["apply", str(good)]) == 0
    assert "changed 1 string(s)" in capsys.readouterr().out

    bad = returned(tmp_path, locales, {"camp.left": "{{name}} இல் படுக்கைகள்"})
    assert review.main(["apply", str(bad)]) == 1
    err = capsys.readouterr().err
    assert "camp.left: placeholders must be exactly" in err
    assert "ta.json was not changed" in err


def test_every_question_points_at_a_real_screen_string() -> None:
    """A renamed key would silently drop its question from the sheet."""
    if not (review.LOCALES / "en.json").exists():  # pragma: no cover - backend checked out alone
        pytest.skip("no frontend directory")
    keys = {row["key"] for row in review.ui_rows()}
    assert set(review.QUESTIONS) <= keys, sorted(set(review.QUESTIONS) - keys)
    asked = [row for row in review.ui_rows() if row["question_for_you"]]
    assert len(asked) == len(review.QUESTIONS)


def test_a_question_travels_with_its_row(tmp_path: Path) -> None:
    folder = tmp_path / "loc"
    folder.mkdir()
    (folder / "en.json").write_text(json.dumps({"urgency": {"high": "High", "x": "X"}}))
    (folder / "ta.json").write_text(
        json.dumps({"urgency": {"high": "அவசரம்", "x": "எக்ஸ்"}}, ensure_ascii=False),
        encoding="utf-8",
    )

    rows = {row["key"]: row for row in review.ui_rows(folder)}

    assert "same word" in rows["urgency.high"]["question_for_you"]
    assert rows["urgency.x"]["question_for_you"] == ""
